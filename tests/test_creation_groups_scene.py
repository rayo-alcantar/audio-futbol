"""Accessible menus for seeded and manual groups and for format templates."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from audiofutbol.data.creations import CreationLibrary, catalogue_ref
from audiofutbol.data.csv_loader import create_generic_team
from audiofutbol.domain.creation_templates import TEMPLATES
from audiofutbol.domain.creations import FORMATS, SEEDINGS, TournamentDraft
from audiofutbol.engine.paths import AppPaths
from audiofutbol.scenes import creation, creation_common, creation_tournaments


def _context(tmp_path: Path, interactions: tuple[str | None, ...]):
    ui = Mock()
    sequence = iter(interactions)

    def menu(title, options):
        choice = next(sequence)
        return options.index(choice) if choice is not None else None

    ui.menu.side_effect = menu
    ui.confirm.return_value = True
    ui.choose_team.side_effect = lambda title, teams: teams[0]
    return SimpleNamespace(
        paths=AppPaths(tmp_path), ui=ui, audio=Mock(), window=Mock(headless=True), saves=Mock(),
        stadiums=Mock(), config=SimpleNamespace(musica=False), loaded_from_csv=True,
        national_teams=[], extra_national_teams=[],
    )


def _clubs(count: int = 8):
    teams = []
    for i in range(count):
        team = create_generic_team(f"Club {i}", 80 - i)
        team.country = f"País {i % 4}"
        teams.append(team)
    return teams


def _library(tmp_path: Path, teams) -> tuple[CreationLibrary, TournamentDraft]:
    library = CreationLibrary(tmp_path / "saves" / "creaciones" / "biblioteca.json")
    draft = TournamentDraft("Copa de grupos", "club", "grupos", 8, teams=tuple(map(catalogue_ref, teams)))
    library.save(draft)
    return library, draft


def test_wizard_builds_seeded_groups_in_manual_mode_and_previews_them(monkeypatch, tmp_path: Path) -> None:
    teams = _clubs()
    ctx = _context(tmp_path, (
        "Torneo", "Clubes", FORMATS["grupos"].label, "8 equipos", "Una vuelta",
        "Partido único", "Partido único", SEEDINGS["manual"],
        "Elegir participantes", "Completar los cupos libres", "Con los mejores del catálogo", "Volver",
        "Armar los grupos", "Sortear los grupos con bombos", "Escuchar los grupos", "Volver",
        "Probar el torneo", "Volver", "Volver",
    ))
    answers = iter(("Copa de bombos", ""))
    monkeypatch.setattr(creation_common, "text_entry", lambda *args, **kwargs: next(answers))
    monkeypatch.setattr(creation_tournaments, "catalogue", lambda *_: {catalogue_ref(t).key: t for t in teams})
    hub = Mock()
    monkeypatch.setattr(creation_tournaments, "run_league_hub", hub)
    creation.run_creation_menu(ctx)
    engine = hub.call_args.args[1]
    assert [len(group) for group in engine.groups] == [4, 4]
    saved = next(iter(CreationLibrary(ctx.paths.saves_dir / "creaciones" / "biblioteca.json").drafts.values()))
    assert saved.seeding == "manual" and len(saved.group_slots) == 8
    assert saved.issues() == []


def test_assigning_a_team_to_a_group_asks_before_switching_to_manual(monkeypatch, tmp_path: Path) -> None:
    teams = _clubs()
    library, draft = _library(tmp_path, teams)
    ctx = _context(tmp_path, (
        "Asignar un equipo a un grupo", "Club 3, sin grupo", "Grupo B, 0 de 4 equipos",
        "Escuchar los grupos", "Volver",
    ))
    monkeypatch.setattr(creation_tournaments, "catalogue", lambda *_: {catalogue_ref(t).key: t for t in teams})
    result = creation_tournaments._groups(ctx, library, draft)
    ctx.ui.confirm.assert_called_once()
    assert result.seeding == "manual"
    assert result.group_map() == {catalogue_ref(teams[3]).key: 1}
    ctx.ui.reader.assert_called_once()
    assert any("Grupo B: Club 3." in line for line in ctx.ui.reader.call_args.args[1])
    assert CreationLibrary(library.path).drafts[draft.id] == result


def test_full_group_is_not_offered_and_unassigning_frees_the_slot(monkeypatch, tmp_path: Path) -> None:
    teams = _clubs()
    library, draft = _library(tmp_path, teams)
    slots = tuple((catalogue_ref(t).key, 0) for t in teams[:4])
    draft = replace(draft, seeding="manual", group_slots=slots)
    library.save(draft)
    ctx = _context(tmp_path, (
        "Asignar un equipo a un grupo", "Club 5, sin grupo", "Grupo B, 0 de 4 equipos",
        "Quitar un equipo de su grupo", "Club 0, grupo A", "Volver",
    ))
    result = creation_tournaments._groups(ctx, library, draft)
    group_choices = ctx.ui.menu.call_args_list[2].args[1]
    assert group_choices == ["Grupo B, 0 de 4 equipos", "Volver"]  # Grupo A ya está lleno.
    assert result.group_map() == {
        catalogue_ref(teams[1]).key: 0, catalogue_ref(teams[2]).key: 0,
        catalogue_ref(teams[3]).key: 0, catalogue_ref(teams[5]).key: 1,
    }
    ctx.ui.confirm.assert_not_called()


def test_drawing_requires_all_participants(monkeypatch, tmp_path: Path) -> None:
    teams = _clubs()
    library, draft = _library(tmp_path, teams)
    draft = replace(draft, teams=draft.teams[:5])
    ctx = _context(tmp_path, ("Sortear los grupos con bombos", "Volver"))
    monkeypatch.setattr(creation_tournaments, "catalogue", lambda *_: {catalogue_ref(t).key: t for t in teams})
    result = creation_tournaments._groups(ctx, library, draft)
    assert result.group_slots == ()
    assert any("Primero completa los 8 participantes" in call.args[0] for call in ctx.ui.speak.call_args_list)


def test_applying_a_template_changes_rules_and_keeps_participants(monkeypatch, tmp_path: Path) -> None:
    teams = _clubs()
    library, draft = _library(tmp_path, teams)
    template = next(item for item in TEMPLATES if item.key == "copa_corta_clubes")
    ctx = _context(tmp_path, ("Aplicar una plantilla de formato", template.label, "Volver", "Volver"))
    creation_tournaments.edit_tournament(ctx, library, draft)
    saved = CreationLibrary(library.path).drafts[draft.id]
    assert (saved.format, saved.team_count, saved.knockout_legs, len(saved.teams)) == ("eliminacion", 16, 2, 8)
    ctx.ui.confirm.assert_called_once()


def test_group_menu_item_only_appears_for_group_tournaments(tmp_path: Path) -> None:
    teams = _clubs()
    library, draft = _library(tmp_path, teams)
    titles = []

    def menu(title, options):
        titles.append(list(options))
        return None

    ctx = _context(tmp_path, ())
    ctx.ui.menu.side_effect = menu
    creation_tournaments.edit_tournament(ctx, library, draft)
    assert "Armar los grupos" in titles[0] and "Aplicar una plantilla de formato" in titles[0]
    league = TournamentDraft("Liga", "club", "liga", 8, teams=draft.teams)
    creation_tournaments.edit_tournament(ctx, library, league)
    assert "Armar los grupos" not in titles[1]


def test_swapping_a_participant_keeps_the_manual_group(tmp_path, monkeypatch):
    teams = _clubs(9)
    library, draft = _library(tmp_path, teams[:8])
    slots = tuple((ref.key, i // 4) for i, ref in enumerate(draft.teams))
    draft = replace(draft, seeding="manual", group_slots=slots)
    ctx = _context(tmp_path, ("Reemplazar equipo", "Club 4", "Volver"))
    monkeypatch.setattr(creation_tournaments, "catalogue", lambda *_: {catalogue_ref(t).key: t for t in teams})
    monkeypatch.setattr(creation_tournaments, "_entrant", lambda *_: catalogue_ref(teams[8]))
    updated = creation_tournaments._participants(ctx, library, draft)
    assert updated.issues() == []
    assert updated.group_map()[catalogue_ref(teams[8]).key] == 1
    assert draft.teams[4].key not in updated.group_map()
    assert CreationLibrary(library.path).drafts[draft.id] == updated
