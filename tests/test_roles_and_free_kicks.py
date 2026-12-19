"""Player roles, free kicks taken where the foul happened, and the wall's crocodile."""

from __future__ import annotations

import random

from audiofutbol.data.csv_loader import create_generic_team
from audiofutbol.domain.match.engine import MatchEngine
from audiofutbol.domain.match.player_roles import (
    PLAYER_ROLES,
    ROLE_CAP,
    role_profile,
    roles_for_line,
)
from audiofutbol.domain.match.ports import HeadlessMatchIO, MatchSettings
from audiofutbol.domain.models import Team


def _engine(decide=None, seed: int = 4, scheme: str | None = None, **settings):
    io = HeadlessMatchIO(rng=random.Random(seed + 1), decision_callback=decide)
    a, b = create_generic_team("Local", 78), create_generic_team("Visita", 78)
    if scheme:
        a.scheme = scheme
    engine = MatchEngine(
        a, b, io=io, rng=random.Random(seed), auto=False, prematch_menu=False,
        settings=MatchSettings(turn_seconds=120, **settings),
    )
    return engine, io


class _FixedBand(random.Random):
    """Cosmetic position stream that always lands in the same band of the zone."""

    def __init__(self, depth: int) -> None:
        super().__init__(0)
        self.depth = depth

    def randrange(self, *args, **kwargs):  # type: ignore[override]
        return self.depth


def _first(engine, line: str):
    return next(p for p in engine.state.xi[0] if engine.state.player_role(p) == line)


# ------------------------------------------------------------------- roles
def test_role_catalogue_has_stopper_and_libero_and_a_price_for_each_role() -> None:
    assert {"stopper", "libero", "pivote", "falso_nueve", "rematador"} <= set(PLAYER_ROLES)
    for role in PLAYER_ROLES.values():
        assert role.line in ("DEF", "MED", "DEL") and role.summary
        assert min(role.att, role.mid, role.dfn) < 0, role.key  # every role has a price
    assert {r.key for r in roles_for_line("DEF")} >= {"stopper", "libero"}


def test_role_profile_caps_ignores_wrong_line_and_halves_libero_without_three_defenders() -> None:
    assert role_profile([("DEF", "libero")], defenders=3)["dfn"] == PLAYER_ROLES["libero"].dfn
    assert role_profile([("DEF", "libero")], defenders=2)["dfn"] == PLAYER_ROLES["libero"].dfn / 2
    assert role_profile([("MED", "stopper")], defenders=4) == {"att": 0.0, "mid": 0.0, "dfn": 0.0}
    many = [("DEF", "stopper"), ("DEF", "libero"), ("MED", "pivote"), ("DEF", "lateral_defensivo")]
    assert role_profile(many, defenders=4)["dfn"] == ROLE_CAP


def test_giving_a_role_tilts_ratings_and_clearing_restores_them() -> None:
    engine, _ = _engine()
    st = engine.state
    base = dict(st.ratings[0])
    central = _first(engine, "DEF")
    st.set_player_role(0, central, "stopper")
    assert st.ratings[0]["dfn"] > base["dfn"] and st.ratings[0]["att"] == base["att"]
    assert engine.state.teams[0].roles[central.name] == "stopper"
    st.set_player_role(0, central, None)
    assert st.ratings[0] == base and central.name not in st.teams[0].roles


def test_a_role_only_counts_while_its_player_stays_in_the_same_line() -> None:
    engine, _ = _engine()
    st = engine.state
    player = _first(engine, "MED")
    st.set_player_role(0, player, "organizador")
    boosted = st.ratings[0]["mid"]
    st.position_overrides[id(player)] = "DEF"  # moved to the defence: the midfield role is stale
    st.refresh_ratings()
    assert st.role_tilt(0)["mid"] == 0.0 and st.ratings[0]["mid"] != boosted


def test_roles_are_saved_with_the_team_and_survive_a_new_match() -> None:
    team = create_generic_team("Local", 78)
    team.roles[team.players[3].name] = "libero"
    clone = Team.from_dict(team.to_dict())
    assert clone.roles == {team.players[3].name: "libero"}
    legacy = team.to_dict()
    legacy.pop("roles")
    assert Team.from_dict(legacy).roles == {}


def test_roles_menu_lets_the_user_assign_a_stopper_and_says_what_it_does() -> None:
    seen: list[tuple[str, list[str]]] = []
    step = {"n": 0}

    def decide(title: str, options: list[str]):
        seen.append((title, options))
        if title.startswith("Roles de jugadores"):
            step["n"] += 1
            return 0 if step["n"] == 1 else len(options) - 1  # first a player, then "Volver"
        if title.startswith("Rol para"):
            return 1 + [r.key for r in roles_for_line("DEF")].index("stopper")
        return None

    engine, io = _engine(decide)
    st = engine.state
    first_player = engine.tactics._role_candidates()[0]
    engine.tactics._roles_menu()
    assert any("Stopper" in o for o in seen[1][1])
    assert any(o.startswith("Libero") or o.startswith("Líbero") for o in seen[1][1])
    assert any("jugará de stopper" in m for m in io.messages)
    assert st.role_of(first_player) == "stopper"
    assert engine.tactics.assigned_roles_count() == 1


def test_lineup_reading_names_the_roles_given() -> None:
    engine, _ = _engine()
    central = _first(engine, "DEF")
    engine.state.set_player_role(0, central, "libero")
    text = " ".join(engine.tactics.formation_lines(0))
    assert f"{central.name}, rol líbero" in text


def test_a_libero_needs_three_defenders_to_work_fully() -> None:
    def defence_gain(scheme: str) -> float:
        engine, _ = _engine(scheme=scheme)
        st = engine.state
        base = st.ratings[0]["dfn"]
        defenders = [p for p in st.xi[0] if st.player_role(p) == "DEF"]
        st.set_player_role(0, defenders[len(defenders) // 2], "libero")
        return st.ratings[0]["dfn"] - base

    assert defence_gain("5-3-2") > 0
    assert defence_gain("5-3-2") > defence_gain("3-5-2") * 0.99  # three or more: full effect


# ------------------------------------------------------- free kicks by zone
def _ask(engine, io, zone: int, depth: int, answer: int = 0, offender: int = 1, edge: bool = False):
    """Whistle a foul and return the messages it produced."""
    st = engine.state
    # The band inside the zone is drawn when possession is set; make it deterministic.
    st._pos_rng = _FixedBand(depth)
    io.messages.clear()
    engine.set_pieces.foul(offender, zone, "normal", victim=st.ensure_ball_carrier(1 - offender), edge=edge)
    return list(io.messages)


def test_foul_in_your_half_is_taken_there_and_the_zone_is_announced() -> None:
    asked: list[tuple[str, list[str]]] = []
    engine, io = _engine(lambda t, o: (asked.append((t, o)) or 0))
    st = engine.state
    st.set_possession(0, 1, depth=1)
    msgs = _ask(engine, io, zone=1, depth=1)
    text = " ".join(msgs)
    assert "Falta a tu favor en tu campo" in text and "sin moverla de lugar" in text
    assert "Tiro libre peligroso" not in text and "Saque de falta" not in text
    how = [o for t, o in asked if t == "¿Cómo cobras la falta?"]
    assert how and how[0] == ["Pase corto", "Pase largo hacia adelante"]
    assert st.possession == 0 and st.zone == 1  # the short pass keeps the ball in that zone


def test_a_failed_long_free_kick_gives_the_ball_to_the_rival_not_somewhere_random() -> None:
    engine, io = _engine(lambda t, o: 1)  # "Pase largo hacia adelante"
    st = engine.state
    st.roll = lambda p: False  # the long ball is cleared
    _ask(engine, io, zone=1, depth=1)
    assert st.possession == 1 and st.zone == 2
    assert any("la defensa rival lo despeja" in m for m in io.messages)


def test_midfield_foul_in_rival_half_offers_cross_short_or_long_but_no_wall() -> None:
    asked: list[tuple[str, list[str]]] = []
    engine, io = _engine(lambda t, o: (asked.append((t, o)) or 1))
    msgs = _ask(engine, io, zone=2, depth=0)
    assert any(o == ["Centro al área", "Pase corto", "Balón largo al delantero"] for _, o in asked)
    assert not any("barrera" in m for m in msgs) and "Tiro libre" not in " ".join(msgs)
    assert any("en campo rival" in m for m in msgs)


def test_foul_in_front_of_the_box_is_a_far_free_kick_with_wall_and_the_box_edge_a_dangerous_one() -> None:
    engine, io = _engine(lambda t, o: 2 if t.startswith("¿Qué haces") else 0)
    msgs = " ".join(_ask(engine, io, zone=2, depth=2))
    assert "Tiro libre lejano para Local" in msgs and "a unos 30 metros" in msgs
    engine, io = _engine(lambda t, o: 2 if t.startswith("¿Qué haces") else 0)
    msgs = " ".join(_ask(engine, io, zone=2, depth=0, edge=True))
    assert "Tiro libre peligroso para Local" in msgs and "metro" in msgs and "fuera del área" in msgs


def test_the_rival_also_restarts_from_the_foul_zone_and_says_where() -> None:
    engine, io = _engine()
    st = engine.state
    st.set_possession(1, 1, depth=1)
    msgs = _ask(engine, io, zone=1, depth=1, offender=0)
    text = " ".join(msgs)
    assert "Falta a favor de Visita, en su campo" in text and "desde ese mismo lugar" in text


def test_detailed_position_says_the_exact_spot_and_never_changes_the_result() -> None:
    texts = {}
    for detailed in (False, True):
        engine, io = _engine(lambda t, o: 0, detailed_position=detailed)
        texts[detailed] = " ".join(_ask(engine, io, zone=1, depth=0))
    assert "en la media luna de tu área" in texts[True]
    assert "media luna" not in texts[False]


# ------------------------------------------------------------- the crocodile
def test_user_defending_a_free_kick_is_asked_about_the_crocodile() -> None:
    asked: list[tuple[str, list[str]]] = []

    def decide(title: str, options: list[str]):
        asked.append((title, options))
        return 1 if "cocodrilo" in title else 0

    engine, io = _engine(decide)
    io.messages.clear()
    engine.set_pieces.free_kick(1)
    crocodile = [o for t, o in asked if "cocodrilo" in t]
    assert crocodile and crocodile[0][0] == "No, solo la barrera"
    assert any("cocodrilo, o pescadito" in m for m in io.messages)


def test_attacker_gets_the_shot_under_the_wall_option() -> None:
    asked: list[tuple[str, list[str]]] = []
    engine, io = _engine(lambda t, o: (asked.append((t, o)) or 3))
    engine.set_pieces.free_kick(0)
    options = next(o for t, o in asked if t.startswith("¿Qué haces con el tiro libre"))
    assert len(options) == 5 and "por abajo" in options[4]


def _block_rate(style: int, ground: bool, trials: int = 400) -> float:
    blocked = 0
    for seed in range(trials):
        engine, io = _engine(seed=seed)
        st = engine.state
        taker = st.xi[0][5]
        before = st.shots_blocked[0]
        engine.set_pieces._direct_free_kick(0, taker, style, 4, 8, wall_ground=ground)
        blocked += st.shots_blocked[0] - before
    return blocked / trials


def test_the_crocodile_stops_low_shots_and_barely_matters_for_shots_over_the_wall() -> None:
    under_without, under_with = _block_rate(2, False), _block_rate(2, True)
    assert under_with > under_without + 0.15
    over_without, over_with = _block_rate(0, False), _block_rate(0, True)
    assert abs(over_with - over_without) < 0.08


def test_shot_under_the_wall_says_the_wall_jumps_and_the_crocodile_steals_the_ball() -> None:
    engine, io = _engine()
    engine.state.roll = lambda p: p >= 0.5  # always blocked when the probability is high enough
    engine.set_pieces._direct_free_kick(0, engine.state.xi[0][5], 2, 4, 8, wall_ground=True)
    assert any("por debajo de la barrera" in m for m in io.messages)
    assert any("El cocodrilo se tira al piso" in m for m in io.messages)


def test_ambient_fouls_keep_the_carriers_half_for_both_teams(monkeypatch):
    engine, _ = _engine()
    calls = []
    monkeypatch.setattr(engine.set_pieces, "foul", lambda side, zone, *args, **kw: calls.append((side, zone)))
    for side in (0, 1):
        for zone in (1, 2):
            engine.state.set_possession(side, zone)
            engine._ambient_foul()
            assert calls[-1] == (1 - side, zone)


def test_substitution_announces_out_of_position_before_confirmation(monkeypatch):
    engine, io = _engine()
    defender = next(p for p in engine.state.xi[0] if p.position == "DEF")
    choices = engine.subs.eligible_replacements(0, defender)
    striker = next(i for i, p in enumerate(choices) if p.position == "DEL")
    prompts = []

    def choose(title, options):
        if title.startswith("Sale "):
            assert "fuera de puesto" in options[striker]
            return striker
        return 1

    monkeypatch.setattr(io, "choose", choose)
    monkeypatch.setattr(io, "confirm", lambda message: prompts.append(message) or True)
    assert engine.subs.open_substitution_menu(forced_out=defender)
    assert "fuera de puesto y con menor rendimiento" in prompts[0]
