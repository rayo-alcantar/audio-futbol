"""An equal rival must be a contest: no safe option may win almost every match."""

from __future__ import annotations

import random

import pytest

from audiofutbol.domain.formations import SCHEME_ROWS, SCHEMES, scheme_counts
from audiofutbol.domain.match.balance import block_recovery_zone, short_pass_chance
from audiofutbol.domain.match.engine import MatchEngine
from audiofutbol.domain.match.ports import HeadlessMatchIO, MatchSettings
from audiofutbol.domain.match.state import MatchState
from audiofutbol.domain.models import Player, Team


def _team(name: str, level: int, seed: int) -> Team:
    rng = random.Random(seed)
    players: list[Player] = []
    for position, count in (("POR", 2), ("DEF", 7), ("MED", 7), ("DEL", 5)):
        for _ in range(count):
            number = len(players) + 1
            players.append(Player(f"{name} {number}", position, level + rng.randint(-3, 3), number))
    return Team(name, players)


def _choices(attack: str, seed: int):
    """A person who repeats one safe attack, shoots inside the box and waits in a block."""
    rng = random.Random(seed)

    def pick(title: str, options: list[str]) -> int:
        def index(text: str) -> int | None:
            return next((i for i, label in enumerate(options) if label.startswith(text)), None)

        if title == "¿Qué haces?":
            alone = next((i for i, label in enumerate(options) if "está solo" in label), None)
            for option in (alone, index("Disparo a puerta"), index(attack), index("Pase corto")):
                if option is not None:
                    return option
        if title == "¿Cómo defiendes?":
            return index("Defender en bloque") or 0
        if title.startswith("Descanso"):
            return 1
        return rng.randrange(len(options))

    return pick


def _play(attack: str, seconds: int, matches: int, level: int = 77, rival: int = 77) -> dict[str, float]:
    wins = goals = against = shots = penalties = 0
    for seed in range(matches):
        engine = MatchEngine(
            _team("Local", level, seed), _team("Rival", rival, seed + 5000),
            io=HeadlessMatchIO(rng=random.Random(seed), decision_callback=_choices(attack, seed)),
            settings=MatchSettings(turn_seconds=seconds), rng=random.Random(seed),
            prematch_menu=False, clock=lambda: 0.0,
        )
        taken = []
        original = engine.set_pieces.penalty
        engine.set_pieces.penalty = lambda team, call=original, log=taken: (log.append(team), call(team))[1]
        engine.play()
        wins += engine.state.goals[0] > engine.state.goals[1]
        goals += engine.state.goals[0]
        against += engine.state.goals[1]
        shots += engine.state.shots[0]
        penalties += taken.count(0)
    return {"wins": wins / matches, "goals": goals / matches, "against": against / matches,
            "shots": shots / matches, "penalties": penalties / matches}


@pytest.mark.parametrize("seconds", (60, 30))
@pytest.mark.parametrize("attack", ("Pase corto", "Pase filtrado"))
def test_repeating_one_safe_play_does_not_crush_an_equal_rival(attack, seconds):
    stats = _play(attack, seconds, 40)
    assert .35 <= stats["wins"] <= .82, stats
    assert stats["goals"] < 2.5 and stats["against"] > .2, stats
    assert stats["shots"] < 20, stats
    assert stats["penalties"] < .8, stats


def test_a_better_rival_is_a_real_danger():
    stats = _play("Pase corto", 60, 40, level=70)
    assert stats["wins"] < .6 and stats["against"] > .6, stats


def test_losing_the_ball_in_the_box_is_rarely_a_penalty():
    engine = MatchEngine(_team("Local", 77, 1), _team("Rival", 77, 2), rng=random.Random(4))
    spots = [engine._foul_spot(3) for _ in range(2000)]
    assert 0.08 < sum(zone == 3 for zone, _ in spots) / 2000 < 0.16
    assert all(spot in ((3, False), (2, True)) for spot in spots)
    assert engine._foul_spot(1) == (1, False)


def test_a_low_block_never_recovers_next_to_the_rival_goal():
    assert [block_recovery_zone(z) for z in range(4)] == [1, 1, 1, 0]
    assert short_pass_chance(2) < short_pass_chance(1) < short_pass_chance(0)


@pytest.mark.parametrize("play", ("cross", "corner"))
def test_who_sends_the_ball_in_never_finishes_it(play):
    finished = 0
    for seed in range(250):
        # Nobody defends: only who finishes matters here.
        engine = MatchEngine(_team("Local", 77, seed), _team("Rival", 77, seed + 900), rng=random.Random(seed))
        pieces, state = engine.set_pieces, engine.state
        pieces.aerial_defense = lambda *a, **k: ("sigue", 1.0)
        shots = []
        original = pieces.shot

        def shot(*args, _call=original, _log=shots, **kwargs):
            before = state.shots[1]
            crosser = kwargs.get("crosser")
            picked = []
            for name in ("pick_scorer", "pick_bicycle_taker"):
                pick = getattr(MatchState, name)
                setattr(state, name, lambda *a, _p=pick, **k: picked.append(_p(state, *a, **k)) or picked[-1])
            result = _call(*args, **kwargs)
            if crosser is not None and state.shots[1] > before:
                _log.append((crosser, picked[0]))
            return result

        pieces.shot = shot
        state.set_possession(1, 2, lane=1)
        crosser = max(state.xi[1], key=lambda p: (p.position == "DEL", p.overall))
        if play == "cross":
            pieces.cross(1, crosser=crosser)
        else:
            state.designated_taker = lambda *_: (crosser, None)
            pieces.corner(1)
        finished += len(shots)
        assert all(sender is not finisher for sender, finisher in shots)
    assert finished > 50


def test_narrow_diamond_is_available_with_eleven_slots():
    assert SCHEMES["4-3-1-2"].count("MP") == 1
    assert scheme_counts("4-3-1-2") == {"POR": 1, "DEF": 4, "MED": 4, "DEL": 2}
    assert [c for _, row in SCHEME_ROWS["4-3-1-2"] for c in row] == ["POR", *SCHEMES["4-3-1-2"]]
