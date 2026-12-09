"""Seeded and manual groups, format templates and their persistence in the creator."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from random import Random

import pytest

from audiofutbol.data.creations import (
    CreationLibrary, catalogue_ref, export_package, read_package, squad_from_team,
)
from audiofutbol.data.csv_loader import create_generic_team
from audiofutbol.domain.competitions.created import CreatedTournament, build_created_tournament
from audiofutbol.domain.competitions.group_draw import (
    draw_seeded_groups, groups_from_assignment,
)
from audiofutbol.domain.creation_templates import TEMPLATES, templates_for
from audiofutbol.domain.creations import FORMATS, SEEDINGS, TeamDraft, TournamentDraft
from audiofutbol.domain.models import MatchResult, Team


def _clubs(count: int, *, countries: int = 4) -> list[Team]:
    teams = []
    for i in range(count):
        team = create_generic_team(f"Club {i:02d}", 90 - i)
        team.country = f"País {i % countries}"
        teams.append(team)
    return teams


def _draft(teams: list[Team], **changes) -> TournamentDraft:
    return TournamentDraft("Copa de grupos", "club", "grupos", len(teams),
                           teams=tuple(map(catalogue_ref, teams)), **changes)


def _finish(runner) -> None:
    for _ in range(120):
        if runner.champion is not None:
            return
        for idx, (home, _) in enumerate(runner.pairs):
            runner.register_result(idx, home, MatchResult(goals=(2, 1), penalties=(5, 4)))
        runner.close_step()
    raise AssertionError("El torneo no terminó.")


def test_seeded_draw_gives_each_group_one_team_per_pot_and_separates_countries() -> None:
    teams = _clubs(16)
    for seed in range(20):
        groups = draw_seeded_groups(teams, Random(seed))
        assert len(groups) == 4 and all(len(group) == 4 for group in groups)
        pots = [sorted(teams, key=lambda t: -t.level)[i * 4:(i + 1) * 4] for i in range(4)]
        for group in groups:
            assert all(sum(team in pot for team in group) == 1 for pot in pots)
        # Four countries and four groups can always be split without a clash.
        assert all(len({team.country for team in group}) == 4 for group in groups)


def test_seeded_draw_ignores_missing_countries_and_rejects_odd_sizes() -> None:
    teams = [create_generic_team(f"Selección {i}", 70) for i in range(8)]
    assert all(team.country == "" for team in teams)
    assert len(draw_seeded_groups(teams, Random(1))) == 2
    with pytest.raises(ValueError, match="múltiplos de cuatro"):
        draw_seeded_groups(teams[:6], Random(1))


def test_groups_from_assignment_requires_complete_groups_of_four() -> None:
    teams = _clubs(8)
    assert [len(g) for g in groups_from_assignment(teams, [0, 1] * 4)] == [4, 4]
    with pytest.raises(ValueError, match="exactamente cuatro"):
        groups_from_assignment(teams, [0] * 5 + [1] * 3)
    with pytest.raises(ValueError, match="Falta asignar"):
        groups_from_assignment(teams, [0, 1, 0, 1, 0, 1, 0, None])


def test_manual_groups_are_used_exactly_and_the_tournament_finishes() -> None:
    teams = _clubs(8)
    slots = tuple((catalogue_ref(t).key, 0 if i < 4 else 1) for i, t in enumerate(teams))
    draft = _draft(teams, seeding="manual", group_slots=slots)
    assert draft.issues() == []
    runner = build_created_tournament(draft, teams, 0)
    assert isinstance(runner, CreatedTournament)
    names = [{t.name for t in group} for group in runner.groups]
    assert names == [{t.name for t in teams[:4]}, {t.name for t in teams[4:]}]
    assert {t.group for t in runner.groups[1]} == {"B"}
    _finish(runner)


def test_manual_groups_report_what_is_missing() -> None:
    teams = _clubs(8)
    first = tuple((catalogue_ref(t).key, 0) for t in teams[:4])
    partial = _draft(teams, seeding="manual", group_slots=first)
    assert partial.issues(ready=False) == []
    assert "Faltan 4 equipos por asignar a un grupo." in partial.issues()
    with pytest.raises(ValueError, match="Faltan 4"):
        build_created_tournament(partial, teams, 0)
    crowded = _draft(teams, seeding="manual", group_slots=first + ((catalogue_ref(teams[4]).key, 0),))
    assert "El grupo A tiene más de 4 equipos." in crowded.issues(ready=False)
    unbalanced = _draft(teams, seeding="manual", group_slots=tuple(
        (catalogue_ref(t).key, 0 if i < 3 else 1) for i, t in enumerate(teams[:7])) + (
        (catalogue_ref(teams[7]).key, 1),))
    assert "Cada grupo debe tener exactamente 4 equipos." in unbalanced.issues()


def test_stale_slots_of_removed_teams_never_block_or_leak() -> None:
    teams = _clubs(8)
    slots = tuple((catalogue_ref(t).key, i % 2) for i, t in enumerate(teams))
    draft = _draft(teams, seeding="manual", group_slots=slots)
    smaller = replace(draft, teams=draft.teams[:7])
    assert set(smaller.group_map()) == {ref.key for ref in smaller.teams}
    assert smaller.issues(ready=False) == []


def test_group_options_are_rejected_outside_the_groups_format_or_with_bad_shapes() -> None:
    teams = _clubs(8)
    liga = TournamentDraft("Liga", "club", "liga", 8, teams=tuple(map(catalogue_ref, teams)),
                           seeding="bombos")
    assert "Los grupos solo existen en el formato de grupos y eliminatorias." in liga.issues()
    assert "La forma de armar los grupos no es válida." in _draft(teams, seeding="otro").issues()
    bad = _draft(teams, seeding="manual", group_slots=(("catalogo:club 00", 9),))
    assert "La asignación de grupos no es válida." in bad.issues(ready=False)
    stray = _draft(teams, seeding="azar", group_slots=((catalogue_ref(teams[0]).key, 0),))
    assert "Hay grupos armados a mano, pero el sorteo no está en modo manual." in stray.issues()


def test_seeded_tournament_uses_pots_in_every_run() -> None:
    teams = _clubs(16)
    pots = [sorted(teams, key=lambda t: -t.level)[i * 4:(i + 1) * 4] for i in range(4)]
    names = [{t.name for t in pot} for pot in pots]
    for _ in range(10):
        runner = build_created_tournament(_draft(teams, seeding="bombos"), teams, 0)
        for group in runner.groups:
            assert all(sum(t.name in pot for t in group) == 1 for pot in names)


def test_default_drafts_keep_the_previous_file_format(tmp_path: Path) -> None:
    teams = _clubs(8)
    library = CreationLibrary(tmp_path / "biblioteca.json")
    library.save(_draft(teams))
    saved = json.loads(library.path.read_text(encoding="utf-8"))["borradores"][0]["contenido"]
    assert "seeding" not in saved and "group_slots" not in saved
    # A file written by 0.18.0 has neither field and must still load as random groups.
    reloaded = CreationLibrary(library.path)
    draft = next(iter(reloaded.drafts.values()))
    assert draft.seeding == "azar" and draft.group_slots == ()


def test_manual_groups_roundtrip_through_the_library(tmp_path: Path) -> None:
    teams = _clubs(8)
    slots = tuple((catalogue_ref(t).key, i % 2) for i, t in enumerate(teams))
    draft = _draft(teams, seeding="manual", group_slots=slots)
    library = CreationLibrary(tmp_path / "biblioteca.json")
    library.save(draft)
    assert CreationLibrary(library.path).drafts[draft.id] == draft


def test_importing_a_package_keeps_custom_teams_in_their_manual_groups(tmp_path: Path) -> None:
    teams = _clubs(7)
    custom = TeamDraft(name="Atlético Época", kind="club", country="México", stadium="La Cancha",
                       city="Puebla", players=squad_from_team(create_generic_team("Atlético Época", 72)))
    refs = (*map(catalogue_ref, teams), custom.ref)
    slots = tuple((ref.key, 0 if i < 4 else 1) for i, ref in enumerate(refs))
    draft = TournamentDraft("Copa propia", "club", "grupos", 8, teams=refs, seeding="manual",
                            group_slots=slots)
    path = export_package(draft, {custom.ref.key: custom}, tmp_path / "descargas")
    assert read_package(path)[0] == draft
    library = CreationLibrary(tmp_path / "biblioteca.json")
    imported = library.import_package(path)
    new_custom = imported.teams[-1]
    assert new_custom.key != custom.ref.key and new_custom.key.startswith("borrador:")
    assert imported.group_map()[new_custom.key] == 1
    assert imported.issues() == []


def test_templates_only_use_supported_formats_and_build_working_tournaments() -> None:
    assert templates_for("club") and templates_for("seleccion")
    assert len({item.key for item in TEMPLATES}) == len(TEMPLATES)
    for template in TEMPLATES:
        spec = FORMATS[template.format]
        assert spec.supports(template.kind) and template.team_count in spec.sizes, template.key
        assert template.seeding in SEEDINGS
        teams = _clubs(template.team_count, countries=8)
        base = TournamentDraft("Prueba", template.kind, "liga", 8, teams=tuple(map(catalogue_ref, teams)),
                               stadium="Estadio Neutral", city="Ciudad")
        applied = template.apply(base)
        assert applied.id == base.id and applied.name == base.name
        assert len(applied.teams) == template.team_count and applied.issues() == [], template.key
        runner = build_created_tournament(applied, teams[:template.team_count], 0)
        _finish(runner)


def test_applying_a_template_trims_extra_teams_and_drops_unusable_venues() -> None:
    teams = _clubs(64)
    draft = TournamentDraft("Mi copa", "club", "eliminacion", 64, teams=tuple(map(catalogue_ref, teams)),
                            stadium="Estadio Neutral", city="Ciudad")
    template = next(item for item in TEMPLATES if item.key == "liga_liguilla")
    applied = template.apply(draft)
    assert len(applied.teams) == 18
    assert (applied.stadium, applied.city) == ("", "")  # La final es a ida y vuelta.
    single = next(item for item in TEMPLATES if item.key == "mundial_clubes").apply(draft)
    assert (single.stadium, single.city) == ("Estadio Neutral", "Ciudad")
    assert single.group_slots == () and single.seeding == "bombos"
