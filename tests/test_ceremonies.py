"""Tests for the pre-match walkout, coin toss, trophy presentation and lap of honor."""

from __future__ import annotations

import random

from audiofutbol.data.csv_loader import create_generic_team
from audiofutbol.domain.match.ceremonies import (
    CeremonyBeat,
    is_final_phase,
    play_beats,
    prematch_beats,
    trophy_beats,
)
from audiofutbol.domain.match.engine import MatchEngine
from audiofutbol.domain.match.ports import HeadlessMatchIO, MatchSettings
from audiofutbol.engine.config import GameConfig


def test_is_final_phase_matches_only_real_finals() -> None:
    for name in ("La gran final", "Final", "Final del campeonato", "  la gran final "):
        assert is_final_phase(name), name
    for name in (
        "Semifinales",
        "Semifinales de la liguilla",
        "Cuartos de final",
        "Partido por el tercer lugar",
        "Fase de grupos, jornada 1",
        "La gran final, partido de ida",
        "",
    ):
        assert not is_final_phase(name), name


def test_prematch_beats_toss_is_consistent_with_kickoff_team() -> None:
    for seed in range(40):
        for kickoff in (0, 1):
            beats = prematch_beats(
                user_name="México",
                rival_name="Brasil",
                kickoff_team=kickoff,
                home_index=None,
                is_final=False,
                rng=random.Random(seed),
            )
            assert all(isinstance(b, CeremonyBeat) and b.text for b in beats)
            text = " ".join(b.text for b in beats)
            assert "moneda" in text
            assert any(b.sfx == "volado" for b in beats)
            kicker = "tu equipo, México" if kickoff == 0 else "Brasil"
            assert f"Sacará {kicker}" in text or f"a favor de {kicker}, que elige sacar" in text
            assert "está listo para sacar" in beats[-1].text


def test_prematch_beats_home_side_and_final_flavor() -> None:
    home = prematch_beats(
        user_name="Pumas",
        rival_name="Chivas",
        kickoff_team=0,
        home_index=0,
        is_final=False,
        rng=random.Random(1),
    )
    text = " ".join(b.text for b in home)
    assert text.index("Chivas") < text.index("Pumas")  # visitor walks out first
    assert "silbidos" in text
    assert "himno" not in text

    final = prematch_beats(
        user_name="Pumas",
        rival_name="Chivas",
        kickoff_team=1,
        home_index=None,
        is_final=True,
        rng=random.Random(1),
    )
    assert "gran final" in final[0].text
    assert any("himno" in b.text for b in final)


def test_trophy_beats_variants() -> None:
    mine = trophy_beats(
        title="Mundial", champion="México", runner_up="Brasil", user_name="México",
        third="Francia", rng=random.Random(3),
    )
    text = " ".join(b.text for b in mine)
    assert "vuelta olímpica" in text and "bronce" in text and "Francia" in text
    assert "tu equipo, México" in text.lower() or "Tus jugadores" in text
    assert mine[-1].text == "Termina la ceremonia."

    lost = trophy_beats(
        title="Copa", champion="Brasil", runner_up="México", user_name="México",
        rng=random.Random(3),
    )
    lost_text = " ".join(b.text for b in lost)
    assert "Tu equipo, México, sube a recibir las medallas de subcampeón" in lost_text
    assert "Los jugadores de Brasil" in lost_text
    assert "bronce" not in lost_text

    other = trophy_beats(
        title="Copa", champion="Brasil", runner_up="Chile", user_name="México",
        rng=random.Random(3),
    )
    other_text = " ".join(b.text for b in other)
    assert "Tu equipo" not in other_text and "Tus jugadores" not in other_text
    pans = [b.pan for b in other if b.pan is not None]
    assert min(pans) < 0 < max(pans)  # the lap of honor sweeps across the stereo field


class _SkipIO(HeadlessMatchIO):
    def __init__(self, actions: list[str | None]) -> None:
        super().__init__(rng=random.Random(0))
        self._actions = list(actions)
        self.interrupts: list[bool] = []

    def speak(self, text: str, interrupt: bool = False) -> None:
        self.interrupts.append(interrupt)
        super().speak(text, interrupt=interrupt)

    def wait_or_skip(self, ms: int) -> str | None:
        return self._actions.pop(0) if self._actions else None


def test_play_beats_escape_skips_and_space_interrupts() -> None:
    beats = [CeremonyBeat("Uno."), CeremonyBeat("Dos."), CeremonyBeat("Tres.")]

    io = _SkipIO(["space", None, None])
    assert play_beats(io, beats) is False
    assert io.messages == ["Uno.", "Dos.", "Tres."]
    assert io.interrupts == [False, True, False]

    io = _SkipIO([None, "escape"])
    assert play_beats(io, beats) is True
    assert io.messages == ["Uno.", "Dos.", "Ceremonia omitida."]

    plain = HeadlessMatchIO(rng=random.Random(0))
    assert play_beats(plain, beats) is False
    assert plain.messages == ["Uno.", "Dos.", "Tres."]


def _play(ceremonies: bool, title: str = "Partido") -> tuple[HeadlessMatchIO, MatchEngine]:
    team_a = create_generic_team("Argentina", 86)
    team_b = create_generic_team("Francia", 86)
    io = HeadlessMatchIO(rng=random.Random(778))
    engine = MatchEngine(
        team_a,
        team_b,
        io=io,
        settings=MatchSettings(turn_seconds=120, ceremonies_enabled=ceremonies),
        knockout=True,
        auto=False,
        title=title,
        max_substitutions=5,
        rng=random.Random(777),
    )
    engine.play()
    return io, engine


def test_ceremonies_do_not_change_the_match() -> None:
    plain_io, plain = _play(False)
    show_io, show = _play(True)
    assert show.state.goals == plain.state.goals
    assert show.state.penalties == plain.state.penalties
    assert [m for m in show_io.messages if m not in set(plain_io.messages)]  # only extra lines
    assert "volado" in show_io.sfx_events
    assert "volado" not in plain_io.sfx_events
    # The penalty shootout has its own coin toss, so only the pre-match toss is compared.
    def prematch_toss(messages: list[str]) -> bool:
        return any("moneda" in m and "Empieza lanzando" not in m for m in messages)

    assert prematch_toss(show_io.messages)
    assert not prematch_toss(plain_io.messages)


def test_final_gets_final_flavor_and_auto_matches_skip_ceremonies() -> None:
    io, _ = _play(True, title="La gran final")
    assert any("gran final y el estadio entero" in m for m in io.messages)

    team_a = create_generic_team("Argentina", 86)
    team_b = create_generic_team("Francia", 86)
    rng = random.Random(5)
    auto_io = HeadlessMatchIO(rng=rng)
    MatchEngine(
        team_a,
        team_b,
        io=auto_io,
        settings=MatchSettings(ceremonies_enabled=True),
        auto=True,
        rng=rng,
    ).play()
    assert "volado" not in auto_io.sfx_events


def test_config_ceremonies_flag() -> None:
    cfg = GameConfig()
    assert cfg.ceremonias is True
    assert cfg.to_dict()["ceremonias"] is True
    cfg.ceremonias = "no"  # type: ignore[assignment]
    cfg.clamp()
    assert cfg.ceremonias is True
    cfg.ceremonias = False
    cfg.clamp()
    assert cfg.ceremonias is False
