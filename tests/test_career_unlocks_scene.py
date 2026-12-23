"""Spoken menu for the title progression of the world career."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

from audiofutbol.domain.competitions.career_recruitment import RecruitmentFilter
from audiofutbol.domain.competitions.career_world_catalog import ClubSeed, DivisionLink, WorldLeagueSpec
from audiofutbol.domain.competitions.world_career import WorldCareer
from audiofutbol.scenes import career_unlocks_ui, world_market_scene


def _career() -> WorldCareer:
    leagues, seeds = {}, {}
    for division, country, n in (("upper", "Prueba", 7), ("lower", "Prueba", 7), ("lejos", "Lejos", 6)):
        names = tuple(f"{division}-{i}" for i in range(n))
        for i, name in enumerate(names):
            seeds[name] = ClubSeed(name, name, country, "Europa", 66 + i)
        leagues[division] = WorldLeagueSpec(division, division, country, "Europa", names)
    return WorldCareer.start(leagues, [DivisionLink("upper", "lower", 2)], seeds, {}, "upper", "upper-6", "María DT")


def _title(career: WorldCareer, key: str, title: str) -> None:
    career._on_title(SimpleNamespace(KEY=key, TITLE=title))


def _ctx(*choices: str | None):
    ui = Mock()
    sequence = iter(choices)

    def menu(title, options, initial_index=0):
        choice = next(sequence)
        return options.index(choice) if choice is not None else None

    ui.menu.side_effect = menu
    ui.confirm.return_value = True
    return SimpleNamespace(ui=ui)


def test_menu_enables_reads_and_disables_the_progression_saving_each_change() -> None:
    career, changed = _career(), Mock()
    ctx = _ctx("Activar la progresión por títulos", "Leer mi nivel y el próximo desbloqueo",
               "Desactivar la progresión por títulos", "Volver")
    career_unlocks_ui.run_unlocks_menu(ctx, career, changed)
    assert changed.call_count == 2 and career.unlocks.enabled is False
    assert any("Progresión por títulos activada" in call.args[0] for call in ctx.ui.speak.call_args_list)
    lines = ctx.ui.reader.call_args.args[1]
    assert any("Mercado local" in line for line in lines) and any("Te faltan 2 puntos" in line for line in lines)


def test_declining_the_confirmation_changes_nothing() -> None:
    career, changed = _career(), Mock()
    ctx = _ctx("Activar la progresión por títulos", "Volver")
    ctx.ui.confirm.return_value = False
    career_unlocks_ui.run_unlocks_menu(ctx, career, changed)
    assert career.unlocks.enabled is False and career.unlocks.titles == []
    changed.assert_not_called()


def test_menu_title_and_titles_list_follow_the_prestige() -> None:
    career = _career()
    assert career_unlocks_ui.unlocks_label(career).endswith("desactivada")
    career.unlocks.enable(career)
    _title(career, "upper", "Liga de prueba")
    assert career_unlocks_ui.unlocks_label(career) == "Prestigio y desbloqueos: Mercado regional, 2 puntos"
    ctx = _ctx("Títulos ganados", "Volver")
    career_unlocks_ui.run_unlocks_menu(ctx, career, Mock())
    assert "Liga de prueba" in ctx.ui.reader.call_args.args[1][0]


def test_market_menu_lists_the_prestige_entry_last() -> None:
    career = _career()
    ctx = _ctx(None)
    world_market_scene.run_world_market(ctx, career, Mock())
    options = ctx.ui.menu.call_args.args[1]
    assert options[-2] == "Prestigio y desbloqueos: desactivada" and options[-1] == "Volver"
    assert options[:5] == ["Buscar jugadores y filtrar", "Poner en venta a un jugador", "Negociaciones: 0 abiertas",
                           "Avanzar días hasta novedades", "Dinero y movimientos"]


def test_empty_search_explains_the_market_limit_only_when_the_layer_is_on() -> None:
    career = _career()
    nothing = RecruitmentFilter(name="zzzz")
    ctx = _ctx()
    world_market_scene._results(ctx, career, nothing, Mock())
    assert [c.args[0] for c in ctx.ui.speak.call_args_list] == ["Buscando jugadores.", "No encontré jugadores con estos filtros."]
    career.unlocks.enable(career)
    ctx = _ctx()
    world_market_scene._results(ctx, career, nothing, Mock())
    assert "Tu mercado actual incluye los clubes de tu país" in ctx.ui.speak.call_args_list[-1].args[0]
