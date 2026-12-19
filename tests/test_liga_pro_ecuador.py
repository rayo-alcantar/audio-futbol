"""Data, format and navigation for the LigaPro de Ecuador 2026."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from audiofutbol.data.competition_loader import load_competition_data
from audiofutbol.data.save_manager import SaveManager
from audiofutbol.domain.competitions.club_tournaments import LigaProEcuador
from audiofutbol.domain.competitions.factory import CLUB_COMPETITIONS
from audiofutbol.engine.paths import AppPaths

VALID_POSITIONS = {"POR", "DEF", "MED", "DEL"}


def _new_league(user_id: str = "independiente_del_valle") -> LigaProEcuador:
    spec = CLUB_COMPETITIONS[LigaProEcuador.KEY]
    data, clubs = load_competition_data(AppPaths.detect(), spec.json_filename)
    assert data is not None and clubs is not None
    return LigaProEcuador(data, clubs, clubs[user_id])


def test_registered_competition_and_slots() -> None:
    from audiofutbol.domain.competitions.factory import SAVE_SLOTS

    spec = CLUB_COMPETITIONS[LigaProEcuador.KEY]
    assert spec.cls is LigaProEcuador
    assert spec.json_filename == "liga_pro_ecuador_2026.json"
    assert (LigaProEcuador.KEY, "LigaPro de Ecuador") in SAVE_SLOTS


def test_sixteen_clubs_with_real_squads() -> None:
    league = _new_league()
    assert len(league.teams) == 16
    assert len({t.team_id for t in league.teams}) == 16
    assert len({t.name for t in league.teams}) == 16
    for club in league.teams:
        assert club.country == "Ecuador"
        assert club.stadium and club.city
        assert club.is_real_squad, f"{club.name} has no real squad"
        assert len(club.players) >= 11
        assert len({p.name for p in club.players}) == len(club.players)
        assert len({p.number for p in club.players}) == len(club.players)
        assert all(1 <= p.number <= 99 for p in club.players)
        assert all(p.position in VALID_POSITIONS for p in club.players)
        assert any(p.position == "POR" for p in club.players)
        assert all(50 <= p.overall <= 92 for p in club.players)


def test_initial_phase_then_three_final_groups() -> None:
    league = _new_league()
    assert league.rounds_count == 30
    assert len(league.steps) == 30
    assert league.phase_name().startswith("Fase inicial")

    for _ in range(30):
        league.simulate_remaining()
        league.close_step()

    assert league.final_phase is True
    assert len(league.steps) == 40
    assert len(league.schedule) == 40
    assert [len(grp) for grp in league.groups] == [6, 4, 6]
    # The simulated user can finish in any group. Check every club against its rank.
    labels = ("Hexagonal por el título", "Cuadrangular por el cupo a la Sudamericana", "Hexagonal del descenso")
    for club in league.teams:
        rank = league.ranking[club.name]
        group_index = 0 if rank <= 6 else 1 if rank <= 10 else 2
        assert club in league.groups[group_index]
        assert club.group == labels[group_index]
    assert league.phase_name() == f"{league.user_team.group}, fecha 1 de 10"
    # every club keeps the full tally from the initial stage
    assert all(row["pj"] == 30 for row in league.table.values())


def test_full_season_has_312_matches_and_one_champion() -> None:
    league = _new_league()
    while league.champion is None:
        league.simulate_remaining()
        league.close_step()

    assert len(league.history) == 312
    title, cuad, desc = league.groups
    assert league.champion is title[0]
    assert league.runner_up is title[1]
    assert league.descended == [desc[-1].name, desc[-2].name]
    assert all(league.table[t.name]["pj"] == 40 for t in title)
    assert all(league.table[t.name]["pj"] == 40 for t in desc)
    assert all(league.table[t.name]["pj"] == 36 for t in cuad)
    summary = " ".join(league.final_summary_lines())
    assert league.champion.name in summary
    assert cuad[0].name in summary
    assert desc[-1].name in summary


def test_save_roundtrip_in_the_final_stage(tmp_path: Path) -> None:
    league = _new_league("manta_fc")
    for _ in range(30):
        league.simulate_remaining()
        league.close_step()

    saves = SaveManager(AppPaths(tmp_path))
    assert saves.save(league.KEY, league) is True
    restored = saves.load(league.KEY)
    assert isinstance(restored, LigaProEcuador)
    assert restored.step_idx == league.step_idx
    assert restored.final_phase is True
    assert [len(grp) for grp in restored.groups] == [6, 4, 6]

    while restored.champion is None:
        restored.simulate_remaining()
        restored.close_step()
    assert restored.champion is not None
    assert restored.runner_up is not None
    assert len(restored.descended) == 2


def test_liga_pro_ecuador_reachable_from_new_game_menu(monkeypatch) -> None:
    from audiofutbol.scenes import league_hub, main_menu

    spec = CLUB_COMPETITIONS[LigaProEcuador.KEY]
    labels = iter(
        ("Nuevo juego", "LigaPro de Ecuador", "Usar los participantes oficiales", "Salir")
    )
    ui = Mock()
    ui.menu.side_effect = lambda title, options: options.index(next(labels))
    ui.choose_team.side_effect = lambda title, options: options[0]
    ctx = SimpleNamespace(
        audio=Mock(), ui=ui, paths=AppPaths.detect(), window=Mock(), national_teams=[],
        loaded_from_csv=True, config=SimpleNamespace(musica=False),
        stadiums=Mock(venue_for=lambda team: None),
    )
    hub = Mock()
    monkeypatch.setattr(league_hub, "run_league_hub", hub)
    monkeypatch.setattr(main_menu, "check_updates_on_startup_if_ready", lambda ctx: None)
    main_menu.MainMenuScene().run(ctx)
    hub.assert_called_once()
    league = hub.call_args.args[1]
    assert isinstance(league, LigaProEcuador) and len(league.teams) == 16
    ui.speak.assert_any_call(spec.intro_text)
