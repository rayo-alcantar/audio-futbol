"""Optional title progression: market reach, titles, saves and untouched default behaviour."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from audiofutbol.domain.competitions.career_recruitment import RecruitmentFilter, search_players
from audiofutbol.domain.competitions.career_unlocks import CareerUnlocks, LEVELS, TitleRecord
from audiofutbol.domain.competitions.career_world_catalog import ClubSeed, DivisionLink, WorldLeagueSpec
from audiofutbol.domain.competitions.world_career import WorldCareer, WorldSeasonRecord
from audiofutbol.domain.match.ports import MatchSettings


def _career() -> WorldCareer:
    leagues, seeds = {}, {}
    plan = (("upper", "Prueba", "Europa", 7), ("lower", "Prueba", "Europa", 7),
            ("vecina", "Vecina", "Europa", 6), ("lejos", "Lejos", "Sudamérica", 6))
    for division, country, region, n in plan:
        names = tuple(f"{division}-{i}" for i in range(n))
        for i, name in enumerate(names):
            seeds[name] = ClubSeed(name, name, country, region, 66 + (3 if division == "upper" else 0) + i)
        leagues[division] = WorldLeagueSpec(division, division, country, region, names)
    return WorldCareer.start(leagues, [DivisionLink("upper", "lower", 2)], seeds, {}, "upper", "upper-6", "María DT")


def _sellers(career: WorldCareer) -> set[str]:
    return {seller.name.split("-")[0] for seller, _, _ in search_players(career, RecruitmentFilter())}


def _title(career: WorldCareer, key: str, title: str = "Copa de prueba") -> None:
    career._on_title(SimpleNamespace(KEY=key, TITLE=title))


def test_it_is_off_by_default_and_the_market_stays_open_and_the_save_unchanged() -> None:
    career = _career()
    assert career.unlocks.enabled is False
    assert _sellers(career) == {"upper", "lower", "vecina", "lejos"}
    assert "unlocks" not in career.to_dict()
    _title(career, "upper")  # Sin el modo activo, un título no registra nada.
    assert career.unlocks.titles == [] and "unlocks" not in career.to_dict()


def test_a_new_manager_trades_only_inside_the_own_country() -> None:
    career = _career()
    foreign_seller, foreign_player, _ = next(row for row in search_players(career, RecruitmentFilter())
                                             if row[0].name.startswith("lejos"))
    career.unlocks.enable(career)
    assert career.unlocks.level == 0 and _sellers(career) == {"upper", "lower"}
    with pytest.raises(ValueError, match="fuera de tu mercado"):
        career.negotiations.bid(career, foreign_seller, foreign_player, 1_000)
    with pytest.raises(ValueError, match="fuera de tu mercado"):
        career.buy(foreign_seller, foreign_player, 1_000)
    local_seller, local_player, fee = search_players(career, RecruitmentFilter())[0]
    assert career.negotiations.bid(career, local_seller, local_player, min(fee, career.market.balance)).state == "pending"


def test_titles_open_the_continent_and_then_the_world() -> None:
    career = _career()
    career.unlocks.enable(career)
    _title(career, "upper", "Liga de prueba")
    assert career.unlocks.points == 2 and career.unlocks.level_name == "Mercado regional"
    assert _sellers(career) == {"upper", "lower", "vecina"}
    assert any("Desbloqueaste el mercado regional" in m.text for m in career.inbox)
    _title(career, "libertadores", "Copa Libertadores")
    assert career.unlocks.points == 5 and career.unlocks.level_name == "Mercado mundial"
    assert career.unlocks.allowed_clubs(career) is None
    assert _sellers(career) == {"upper", "lower", "vecina", "lejos"}
    kinds = [title.kind for title in career.unlocks.titles]
    assert kinds == ["liga", "continental"]


def test_winning_a_real_competition_registers_the_title_and_still_pays_the_prize() -> None:
    career = _career()
    career.unlocks.enable(career)
    league = career.league
    close = league.close_step

    def close_and_win():
        last = league.step_idx + 1 == league.rounds_count
        notice = close()
        if last:
            league.champion = league.user_team
        return notice

    league.close_step = close_and_win
    for _ in range(80):
        if league.champion is not None:
            break
        fixture = career.agenda()[0]
        career.prepare_round(fixture)
        career.finish_round(fixture, MatchSettings())
    assert league.champion is league.user_team
    assert [t.title for t in career.unlocks.titles] == [league.TITLE]
    assert any("Premio por ganar" in entry.reason for entry in career.market.ledger)


def test_sales_reach_the_same_clubs_the_manager_can_buy_from() -> None:
    career = _career()
    seen = []
    career.market.offer_for_sale = lambda player, club, clubs: seen.append({c.name.split("-")[0] for c in clubs})
    player = career.club.players[0]
    career.sale_offer(player)
    career.unlocks.enable(career)
    career.sale_offer(player)
    _title(career, "upper")
    career.sale_offer(player)
    _title(career, "libertadores")
    career.sale_offer(player)
    assert seen == [{"upper", "lower"}, {"upper", "lower"}, {"upper", "lower", "vecina"},
                    {"upper", "lower", "vecina", "lejos"}]


def test_enabling_credits_league_titles_already_won_once() -> None:
    career = _career()
    career.closed_seasons.append(WorldSeasonRecord(2026, "upper-6", "Liga de prueba", 1, 70, 3, True, True))
    career.closed_seasons.append(WorldSeasonRecord(2027, "upper-6", "Liga de prueba", 1, 70, 3, True, False))
    career.unlocks.enable(career)
    assert career.unlocks.points == 2
    career.unlocks.disable()
    career.unlocks.enable(career)
    assert career.unlocks.points == 2 and len(career.unlocks.titles) == 1


def test_progress_is_saved_and_old_saves_load_with_the_layer_off() -> None:
    career = _career()
    career.unlocks.enable(career)
    _title(career, "upper")
    saved = json.loads(json.dumps(career.to_dict()))
    restored = WorldCareer.from_dict(saved)
    assert restored.unlocks.enabled and restored.unlocks.titles == career.unlocks.titles
    assert _sellers(restored) == {"upper", "lower", "vecina"}
    del saved["unlocks"]
    assert WorldCareer.from_dict(saved).unlocks == CareerUnlocks()


def test_disabling_reopens_the_market_and_keeps_the_titles() -> None:
    career = _career()
    career.unlocks.enable(career)
    _title(career, "upper")
    career.unlocks.disable()
    assert _sellers(career) == {"upper", "lower", "vecina", "lejos"}
    assert career.unlocks.points == 2 and career.unlocks.lock_hint() == ""


def test_hints_explain_what_is_missing_and_stored_data_is_validated() -> None:
    unlocks = CareerUnlocks(enabled=True)
    assert "Te faltan 2 puntos" in unlocks.lock_hint()
    assert [row[0] for row in LEVELS] == sorted(row[0] for row in LEVELS)
    loaded = CareerUnlocks.from_dict({"enabled": True, "titles": [
        {"year": 2026, "club": "A", "title": "Liga", "kind": "liga"},
        {"year": 2026, "club": "A", "title": "Raro", "kind": "inventado"},
    ]})
    assert loaded.titles == [TitleRecord(2026, "A", "Liga", "liga")]
