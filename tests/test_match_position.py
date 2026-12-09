"""Spoken ball position and "who marks you" callouts: wording only, never the match result."""

from __future__ import annotations

from dataclasses import replace
import random
from types import SimpleNamespace

from audiofutbol.data.csv_loader import create_generic_team
from audiofutbol.domain.match.engine import MatchEngine
from audiofutbol.domain.match.field_position import (
    KICKOFF, POSITION_OWN, POSITION_RIVAL, marker_line, place_text,
)
from audiofutbol.domain.match.ports import HeadlessMatchIO, MatchSettings
from audiofutbol.engine.config import GameConfig
from audiofutbol.domain.match.state import ZONES_OWN, ZONES_RIVAL
from audiofutbol.scenes.base import GameContext


def _engine(seed: int = 4, auto: bool = False, **flags) -> tuple[MatchEngine, HeadlessMatchIO]:
    team_a, team_b = create_generic_team("Argentina", 84), create_generic_team("Francia", 83)
    io = HeadlessMatchIO(rng=random.Random(seed + 500))
    engine = MatchEngine(team_a, team_b, io=io, settings=MatchSettings(**flags), knockout=False,
                         auto=auto, rng=random.Random(seed))
    return engine, io


def test_every_zone_and_band_has_a_distinct_spoken_place_for_both_teams() -> None:
    for table in (POSITION_OWN, POSITION_RIVAL):
        assert sorted(table) == [0, 1, 2, 3]
        texts = [text for bands in table.values() for text in bands]
        assert len(texts) == 12 and len(set(texts)) == 12 and all(texts)
    own_half = " ".join(POSITION_OWN[1])
    assert "media luna" in own_half and "círculo central" in own_half and "tu mitad del terreno" in own_half
    assert "su mitad del terreno" in " ".join(POSITION_RIVAL[1])
    assert place_text(0, 1, KICKOFF) == place_text(1, 1, KICKOFF) == "en el círculo central, en el saque de salida"


def test_default_settings_keep_the_previous_zone_texts() -> None:
    engine, _ = _engine()
    state = engine.state
    for zone in range(4):
        state.zone = zone
        assert state.place_own() == ZONES_OWN[zone] and state.place_rival() == ZONES_RIVAL[zone]
    state.zone = 1
    assert state.place_own(True) in POSITION_OWN[1] or state.place_own(True).startswith("en el círculo central")


def test_entering_a_zone_sets_the_band_from_the_side_the_ball_came_from() -> None:
    engine, _ = _engine(detailed_position=True)
    state = engine.state
    seen_forward, seen_back = set(), set()
    for _ in range(60):
        state.zone = 1
        state.zone = 2
        seen_forward.add(state.depth)
        state.zone = 1
        seen_back.add(state.depth)
    assert seen_forward <= {0, 1} and 0 in seen_forward
    assert seen_back <= {1, 2} and 2 in seen_back


def test_position_wording_never_changes_the_match_result() -> None:
    for seed in (1, 2, 3, 4):
        base_engine, base_io = _engine(seed)
        detail_engine, detail_io = _engine(seed, detailed_position=True)
        base, detail = base_engine.play(), detail_engine.play()
        assert base.goals == detail.goals and base.penalties == detail.penalties
        assert len(base_io.messages) == len(detail_io.messages)
        assert base_io.sfx_events == detail_io.sfx_events
    assert not any("círculo central" in m for m in base_io.messages)
    assert any("círculo central" in m or "media luna" in m for m in detail_io.messages)


def test_the_possession_shortcut_is_always_detailed_and_names_the_marker() -> None:
    engine, io = _engine()
    state = engine.state
    state.set_possession(0, 1, lane=-1, depth=0)
    engine.build_shortcuts()["p"]()
    text = io.messages[-1]
    assert "en la media luna de tu área, por la banda izquierda" in text
    marker = state.current_marker
    assert marker in state.xi[1] and f"Lo marca {marker.name}, el {state.slot_text(marker)}." in text
    state.set_possession(1, 2, depth=1)
    engine.build_shortcuts()["p"]()
    assert "Francia tiene el balón en tu campo, entre el círculo central y tu área" in io.messages[-1]


def test_the_attack_turn_announces_who_comes_out_to_mark_only_when_enabled() -> None:
    for flag, expected in ((True, True), (False, False)):
        engine, io = _engine(marker_callouts=flag)
        engine.state.set_possession(0, 1, lane=0, depth=1)
        engine._attack_turn()
        line = next(m for m in io.messages if m.startswith("Minuto"))
        marker = engine.state.current_marker
        assert (marker is not None and marker.name in line) is expected
    quiet, io = _engine(auto=True, marker_callouts=True)
    quiet.state.set_possession(0, 1, lane=0)
    quiet._attack_turn()
    assert quiet.state.current_marker is None


def test_the_marker_is_a_field_rival_who_stays_until_the_play_changes() -> None:
    engine, _ = _engine(marker_callouts=True)
    state = engine.state
    state.set_possession(0, 2, lane=1)
    first, is_new = state.update_marker()
    assert is_new and first in state.xi[1] and state.player_role(first) != "POR"
    state.turn += 1
    again, is_new = state.update_marker()
    assert again is first and is_new is False
    assert "no te suelta" in marker_line(first.name, "central", 2, False, 1) or "sigue" in marker_line(first.name, "central", 2, False, 0)
    state.turn += 5  # Several turns without this player's ball: the marker is chosen again.
    assert state.update_marker()[0] is not None


def test_markers_are_chosen_on_the_side_of_the_ball_and_by_the_pressing_line() -> None:
    engine, _ = _engine(marker_callouts=True)
    state = engine.state
    state.set_possession(0, 2, lane=-1)
    wide = sum(
        state.side_from_user(1, _pick(state, lane=-1)) == "izquierda" for _ in range(200)
    )
    central = sum(state.side_from_user(1, _pick(state, lane=0)) == "izquierda" for _ in range(200))
    assert wide > central + 30
    own_box = {state.player_role(_pick(state, lane=0, zone=0)) for _ in range(100)}
    assert "DEL" in own_box and "POR" not in own_box
    their_box = [state.player_role(_pick(state, lane=0, zone=3)) for _ in range(100)]
    assert their_box.count("DEF") > 60


def _pick(state, *, lane: int, zone: int = 2):
    state.set_possession(0, zone, lane=lane)
    state._marker_key = None
    return state.update_marker()[0]


def test_the_dribble_is_a_duel_against_the_announced_marker() -> None:
    engine, io = _engine(marker_callouts=True)
    state = engine.state
    state.set_possession(0, 1, lane=0)
    marker, _ = state.update_marker()
    carrier = state.ensure_ball_carrier(0)
    engine._dribble(1, carrier, 0.0)
    assert any(marker.name in m for m in io.messages)


def test_new_options_default_on_reach_the_match_and_survive_a_bad_config() -> None:
    cfg = GameConfig()
    assert cfg.posicion_detallada is True and cfg.marcaje_anunciado is True
    settings = GameContext.match_settings(SimpleNamespace(config=cfg))
    assert settings.detailed_position is True and settings.marker_callouts is True
    cfg.posicion_detallada, cfg.marcaje_anunciado = "si", 3
    cfg.clamp()
    assert cfg.posicion_detallada is True and cfg.marcaje_anunciado is True
    off = replace(GameConfig(), posicion_detallada=False, marcaje_anunciado=False)
    assert off.to_dict()["posicion_detallada"] is False and off.to_dict()["marcaje_anunciado"] is False
