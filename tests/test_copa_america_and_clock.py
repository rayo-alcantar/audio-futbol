"""Copa América, exact 45:00 half, real added time and ball-carrier fouls."""

from __future__ import annotations

import json
import random

from audiofutbol.data.csv_loader import create_generic_team
from audiofutbol.domain.competitions.copa_america import (
    FIELD_SIZE,
    OFFICIAL_FIELD,
    CopaAmerica,
    official_field,
)
from audiofutbol.domain.competitions.factory import SAVE_SLOTS, deserialize_competition
from audiofutbol.domain.match.engine import (
    IDLE_GRACE_SECONDS,
    MAX_ADDED_MINUTES,
    NORMAL_ADDED_MINUTES,
    MatchEngine,
)
from audiofutbol.domain.match.ports import HeadlessMatchIO, MatchSettings


def _pool():
    return [create_generic_team(name, 80) for name in OFFICIAL_FIELD] + [
        create_generic_team("Italia", 85)
    ]


def test_official_field_has_sixteen_teams_and_replaces_missing_ones() -> None:
    teams, missing = official_field(_pool())
    assert len(teams) == FIELD_SIZE and not missing
    teams, missing = official_field([t for t in _pool() if t.name != "Jamaica"])
    assert len(teams) == FIELD_SIZE and missing == ["Jamaica"]


def test_copa_america_plays_saves_and_loads() -> None:
    teams, _ = official_field(_pool())
    cup = CopaAmerica(teams, teams[0])
    assert cup.group_count == 4 and ("copa_america", "Copa América") in SAVE_SLOTS
    loaded = deserialize_competition(json.loads(json.dumps(cup.to_dict())))
    assert isinstance(loaded, CopaAmerica) and loaded.KEY == "copa_america"
    for _ in range(30):
        if cup.champion is not None:
            break
        cup.simulate_remaining()
        cup.close_phase()
    assert cup.champion is not None


def _engine(seed: int, turn_seconds: int = 60, clock=None) -> tuple[HeadlessMatchIO, MatchEngine]:
    io = HeadlessMatchIO(rng=random.Random(seed))
    engine = MatchEngine(
        create_generic_team("A", 80),
        create_generic_team("B", 80),
        io=io,
        settings=MatchSettings(turn_seconds=turn_seconds),
        rng=random.Random(seed),
        clock=clock,
    )
    return io, engine


def test_half_ends_at_exactly_45_minutes() -> None:
    for seconds in (60, 30):
        _, engine = _engine(1, seconds)
        assert engine.state.halftime_turn * seconds == 45 * 60


def test_added_time_reads_like_the_board_and_clock_restarts() -> None:
    io, engine = _engine(5)
    engine.play()
    assert any("Minuto 45 más 1" in m for m in io.messages)
    assert any("Minuto 90 más 1" in m for m in io.messages)
    assert engine.state.added_base is None
    assert engine.state.minute() >= 90


def test_added_time_caps_normal_stoppages_and_allows_fifteen_with_idle_time() -> None:
    io, engine = _engine(2)
    engine.state.lost_seconds = 3 * 3600
    assert engine._added_time(45) == NORMAL_ADDED_MINUTES
    io, engine = _engine(2)
    engine.state.lost_seconds = 3 * 3600
    engine.state.idle_seconds = 3 * 3600
    assert engine._added_time(45) == MAX_ADDED_MINUTES
    assert any(f"{MAX_ADDED_MINUTES} minutos de tiempo añadido" in m for m in io.messages)


def test_idle_live_ball_wait_is_made_up() -> None:
    _, engine = _engine(3)
    engine._register_idle(IDLE_GRACE_SECONDS - 1, dead_ball=False)
    assert engine.state.lost_seconds == 0
    engine._register_idle(IDLE_GRACE_SECONDS + 600, dead_ball=True)
    assert engine.state.lost_seconds == 0
    engine._register_idle(IDLE_GRACE_SECONDS + 600, dead_ball=False)
    assert engine.state.lost_seconds == 600
    io, _ = _engine(3)
    engine._added_time(45)
    assert engine.state.idle_seconds == 0


def test_ambient_fouls_are_rarer_than_before() -> None:
    total = 0
    for seed in range(10):
        _, engine = _engine(seed)
        engine.play()
        total += sum(engine.state.fouls)
    assert total / 10 < 18
