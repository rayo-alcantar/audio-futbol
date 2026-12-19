"""Club tournaments and shared league and cup formats."""

from __future__ import annotations

from itertools import groupby
import random
from typing import Any

from audiofutbol.domain.competitions.nations_league import NationsLeague, VenueLookup
from audiofutbol.domain.competitions.scheduling import (
    build_circle_schedule,
    group_schedule_patterns,
)
from audiofutbol.domain.models import Team


class ClubTournament(NationsLeague):
    """Base for club tournaments sharing NationsLeague standings/knockout mechanics."""

    KEY = "clubes"
    TITLE = "Torneo de clubes"
    UNIT_LABEL = "equipo"
    NO_EXTRA_TIME = False
    ROUND_NAMES: dict[Any, str] = {}

    def _init_club_base(self, teams: list[Team], user_team: Team) -> None:
        super().__init__(teams, user_team, away_goals_rule=False, _skip_init=True)
        self.final_venue = self.FINAL_VENUE

    def phase_name(self) -> str:
        kind, data = self.steps[self.step_idx]
        if kind == "liga":
            phase_label = self.LEAGUE_PHASE_LABEL.replace("la ", "", 1).capitalize()
            return f"{phase_label}, jornada {data + 1} de {self.rounds_count}"
        name = self.ROUND_NAMES[data]
        if kind == "unico":
            return name
        leg = "ida" if kind == "ida" else "vuelta"
        return f"{name}, partido de {leg}"

    def group_of(self, team: Team) -> list[Team]:
        assert self.groups is not None
        for grp in self.groups:
            if team in grp:
                return grp
        return self.groups[0]

    def _sort_group(self, grp: list[Team]) -> list[Team]:
        return sorted(grp, key=self._sort_key)

    def standings(self) -> list[Team]:
        assert self.groups is not None
        out: list[Team] = []
        for grp in self.groups:
            out.extend(self._sort_group(grp))
        return out

    def user_position(self) -> tuple[int, dict[str, int]]:
        order = self._sort_group(self.group_of(self.user_team))
        return order.index(self.user_team) + 1, self.table[self.user_team.name]

    def zone_label(self, rank: int, finished: bool) -> str:
        return ""

    def table_lines(self) -> list[str]:
        assert self.groups is not None
        out: list[str] = []
        finished = self.step_type() != "liga" or self.champion is not None
        for grp in self.groups:
            if len(self.groups) > 1 and grp[0].group:
                out.append(f"Grupo {grp[0].group}.")
            for idx, team in enumerate(self._sort_group(grp)):
                row = self.table[team.name]
                mine = ". Es tu equipo" if team is self.user_team else ""
                out.append(
                    f"{idx + 1}. {team.name}, {row['pts']} puntos, {row['pj']} jugados, "
                    f"{row['g']} ganados, {row['e']} empatados, {row['p']} perdidos, "
                    f"goles {row['gf']} a {row['gc']}, diferencia {row['gf'] - row['gc']:+d}, "
                    f"fair play {row.get('fp', 0)}. De local {row.get('lpts', 0)} puntos, "
                    f"de visitante {row.get('vpts', 0)} puntos. "
                    f"{self.zone_label(idx + 1, finished)}{mine}"
                )
        return out

    def _winners(self) -> list[Team]:
        return [self.tie_winner(c) for c in self.ties]

    def _losers(self) -> list[Team]:
        return [self.tie_loser(c) for c in self.ties]

    def _round_notice(self, losers: list[Team]) -> str:
        if self.user_team in losers:
            self.user_eliminated = True
            return f"{self.user_team.name} queda eliminado."
        if not self.user_eliminated:
            return f"{self.user_team.name} pasa a la siguiente ronda."
        return ""

    def match_kwargs(self, idx: int, first_team: Team) -> dict[str, Any]:
        kwargs = super().match_kwargs(idx, first_team)
        if kwargs:
            kwargs["no_extra_time"] = self.NO_EXTRA_TIME
        return kwargs

    def _finish_final(self) -> str:
        tie = self.ties[0]
        self.champion = self.tie_winner(tie)
        self.runner_up = self.tie_loser(tie)
        return f"{self.champion.name} es el campeón de la {self.TITLE}."


class ChampionsLeague(ClubTournament):
    """UEFA Champions League 2026-27: 36 clubs, 8-match league phase, playoff, KO, final."""

    KEY = "champions"
    TITLE = "Liga de Campeones de la UEFA"
    LEAGUE_PHASE_LABEL = "la fase de liga"
    FINAL_VENUE = ("Riyadh Air Metropolitano", "Madrid")
    ROUND_NAMES = {
        "po": "Play-off de eliminación",
        16: "Octavos de final",
        8: "Cuartos de final",
        4: "Semifinales",
        2: "La gran final",
    }

    def __init__(
        self,
        data: dict[str, Any] | None,
        teams_by_id: dict[str, Team],
        user_team: Team,
        _skip_init: bool = False,
    ) -> None:
        self._init_club_base(list(teams_by_id.values()), user_team)
        self.groups = [self.teams]
        self.rounds_count = 8
        self.qualify_count = 24
        self.direct_qualifiers: list[Team] = []
        if not _skip_init and data is not None:
            phase = [f for f in data["fases"] if f["id"] == "fase_liga"][0]
            self.schedule = [
                [
                    (teams_by_id[p["local"]], teams_by_id[p["visitante"]])
                    for p in rnd["partidos"]
                ]
                for rnd in sorted(phase["jornadas"], key=lambda j: j["numero"])
            ]
            self.steps = [("liga", k) for k in range(self.rounds_count)]
            for rnd_key in ("po", 16, 8, 4):
                self.steps.append(("ida", rnd_key))
                self.steps.append(("vuelta", rnd_key))
            self.steps.append(("unico", 2))
            self._prepare_step()

    def zone_label(self, rank: int, finished: bool) -> str:
        if rank <= 8:
            return "Clasificado directo a octavos" if finished else "En zona de octavos directos"
        if rank <= 24:
            return "Juega el play-off" if finished else "En zona de play-off"
        return "Eliminado" if finished else "Fuera de la zona"

    def position_text(self) -> str:
        rank, row = self.user_position()
        if rank <= 8:
            zone = "Estás en zona de octavos de final directos."
        elif rank <= 24:
            zone = "Estás en zona de play-off. Los 8 primeros pasan directo a octavos."
        else:
            zone = "Estás fuera de la zona de clasificación. Hay que llegar al puesto 24."
        return (
            f"{self.user_team.name} va en el puesto {rank} de {len(self.teams)}, "
            f"con {row['pts']} puntos en {row['pj']} partidos, "
            f"diferencia de goles {row['gf'] - row['gc']:+d}. {zone}"
        )

    def _playoff_ties(self, po: list[Team]) -> list[dict[str, Any]]:
        pots = [
            (po[0:2], po[14:16]),
            (po[2:4], po[12:14]),
            (po[4:6], po[10:12]),
            (po[6:8], po[8:10]),
        ]
        out: list[dict[str, Any]] = []
        for pot_idx, (seeded, unseeded) in enumerate(pots):
            pool = list(unseeded)
            random.shuffle(pool)
            for s, u in zip(seeded, pool):
                tie = self._make_tie(u, s)
                tie["pot"] = pot_idx
                out.append(tie)
        return out

    def _round_of_16_ties(self, winners: list[Team]) -> list[dict[str, Any]]:
        by_pot: dict[int, list[Team]] = {}
        for tie, winner in zip(self.ties, winners):
            by_pot.setdefault(int(tie["pot"]), []).append(winner)
        d = self.direct_qualifiers
        brackets: dict[int, list[dict[str, Any]]] = {}
        for pot_idx, pair in ((3, d[0:2]), (2, d[2:4]), (1, d[4:6]), (0, d[6:8])):
            w = list(by_pot[pot_idx])
            random.shuffle(w)
            brackets[pot_idx] = [self._make_tie(w[0], pair[0]), self._make_tie(w[1], pair[1])]
        return [
            brackets[3][0], brackets[0][0], brackets[2][0], brackets[1][0],
            brackets[1][1], brackets[2][1], brackets[0][1], brackets[3][1],
        ]

    def close_step(self) -> str:
        kind, data = self.steps[self.step_idx]
        notice = ""
        if kind == "liga":
            if data == self.rounds_count - 1:
                order = self.standings()
                self.ranking = {t.name: k + 1 for k, t in enumerate(order)}
                self.direct_qualifiers = order[:8]
                self.qualified = order[:24]
                self.ties = self._playoff_ties(order[8:24])
                pos = self.ranking[self.user_team.name]
                if self.user_team in self.direct_qualifiers:
                    notice = (
                        f"Terminó la fase de liga. {self.user_team.name} termina en el puesto "
                        f"{pos} y pasa directo a octavos de final."
                    )
                elif self.user_team in order[8:24]:
                    notice = (
                        f"Terminó la fase de liga. {self.user_team.name} termina en el puesto "
                        f"{pos} y juega el play-off de eliminación."
                    )
                else:
                    self.user_eliminated = True
                    notice = (
                        f"Terminó la fase de liga. {self.user_team.name} termina en el puesto "
                        f"{pos} y queda eliminado."
                    )
        elif kind == "vuelta":
            winners, losers = self._winners(), self._losers()
            if data == "po":
                if self.user_team in losers:
                    self.user_eliminated = True
                    notice = f"{self.user_team.name} queda eliminado en el play-off."
                elif not self.user_eliminated:
                    notice = f"{self.user_team.name} pasa a octavos de final."
                self.ties = self._round_of_16_ties(winners)
            else:
                notice = self._round_notice(losers)
                self.ties = self._next_round_ties(winners)
                if data == 4:
                    notice = (
                        f"{notice} La final se juega en {self.final_venue[0]}, "
                        f"ciudad de {self.final_venue[1]}, en campo neutral."
                    ).strip()
        elif kind == "unico":
            return self._finish_final()
        self.step_idx += 1
        self._prepare_step()
        return notice

    def to_dict(self) -> dict[str, Any]:
        payload = super().to_dict()
        payload["direct_qualifiers"] = [t.name for t in self.direct_qualifiers]
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChampionsLeague:
        teams = [Team.from_dict(t) for t in data["teams"]]
        by_name = {t.name: t for t in teams}
        inst = cls(None, {t.team_id or t.name: t for t in teams}, by_name[data["user_team"]], _skip_init=True)
        inst._restore_common(data, by_name)
        inst.direct_qualifiers = [by_name[n] for n in data.get("direct_qualifiers", [])]
        return inst


class GroupCup(ClubTournament):
    """Club cup with 4-team double round-robin groups, two-legged KO (no ET), neutral final."""

    KEY = "copa_grupos"
    TITLE = "Copa de clubes"
    LEAGUE_PHASE_LABEL = "la fase de grupos"
    NO_EXTRA_TIME = True
    GROUP_ROUNDS = 6  # 4-team groups: 6 = home and away, 3 = one round-robin
    FINAL_VENUE = ("Estadio Centenario", "Montevideo")
    ROUND_NAMES = {
        32: "Dieciseisavos de final",
        16: "Octavos de final",
        8: "Cuartos de final",
        4: "Semifinales",
        2: "La gran final",
    }

    def __init__(
        self,
        data: dict[str, Any] | None,
        teams_by_id: dict[str, Team],
        user_team: Team,
        _skip_init: bool = False,
    ) -> None:
        self._init_club_base(list(teams_by_id.values()), user_team)
        if not _skip_init:
            if data and data.get("sede_final"):
                self.final_venue = (str(data["sede_final"][0]), str(data["sede_final"][1]))
            if any(t.group is None for t in self.teams):
                self._draw_groups()
            grouped: dict[str, list[Team]] = {}
            for team in self.teams:
                grouped.setdefault(team.group or "A", []).append(team)
            self.groups = [grouped[k] for k in sorted(grouped)]
            self.rounds_count = self.GROUP_ROUNDS
            self.qualify_count = 2 * len(self.groups)
            self.schedule = self._build_group_schedule()
            self.steps = [("liga", k) for k in range(self.rounds_count)]
            t = self.qualify_count
            while t >= 4:
                self.steps.append(("ida", t))
                self.steps.append(("vuelta", t))
                t //= 2
            self.steps.append(("unico", 2))
            self._prepare_step()

    def _draw_groups(self) -> None:
        pool = list(self.teams)
        g_count = len(pool) // 4
        random.shuffle(pool)
        pool.sort(key=lambda t: -t.level)
        pots = [pool[i * g_count : (i + 1) * g_count] for i in range(4)]
        best: list[list[Team]] = []
        best_penalty: int | None = None
        for _ in range(400):
            groups: list[list[Team]] = [[] for _ in range(g_count)]
            for pot in pots:
                shuffled = list(pot)
                random.shuffle(shuffled)
                for grp, team in zip(groups, shuffled):
                    grp.append(team)
            penalty = 0
            for grp in groups:
                counts: dict[str, int] = {}
                for team in grp:
                    counts[team.country] = counts.get(team.country, 0) + 1
                penalty += sum(v * (v - 1) // 2 for v in counts.values())
            if best_penalty is None or penalty < best_penalty:
                best, best_penalty = groups, penalty
        for idx, grp in enumerate(best):
            for team in grp:
                team.group = chr(65 + idx)

    def _build_group_schedule(self) -> list[list[tuple[Team, Team]]]:
        assert self.groups is not None
        rounds: list[list[tuple[Team, Team]]] = [[] for _ in range(self.GROUP_ROUNDS)]
        patterns = group_schedule_patterns()
        for grp in self.groups:
            sampled = random.sample(grp, 4)
            pat = random.choice(patterns)
            # The first three rounds of a pattern already are a full round-robin.
            for r_idx, pairs in enumerate(pat[: self.GROUP_ROUNDS]):
                rounds[r_idx].extend((sampled[h], sampled[v]) for h, v in pairs)
        return rounds

    def _first_ko_round_name(self) -> str:
        return self.ROUND_NAMES.get(self.qualify_count, "la siguiente fase").lower()

    def zone_label(self, rank: int, finished: bool) -> str:
        if rank <= 2:
            return (
                f"Clasificado a {self._first_ko_round_name()}"
                if finished
                else "En zona de clasificación"
            )
        return "Eliminado" if finished else "Fuera de la zona"

    def position_text(self) -> str:
        rank, row = self.user_position()
        zone = (
            "Estás en zona de clasificación."
            if rank <= 2
            else "Estás fuera de la zona de clasificación, que son los dos primeros."
        )
        return (
            f"{self.user_team.name} va en el puesto {rank} de 4 en el grupo {self.user_team.group}, "
            f"con {row['pts']} puntos en {row['pj']} partidos, "
            f"diferencia de goles {row['gf'] - row['gc']:+d}. {zone}"
        )

    def _pair_first_ko(self, winners: list[Team], runners_up: list[Team]) -> list[dict[str, Any]]:
        g_count = len(winners)
        ws, rr = list(winners), list(runners_up)
        random.shuffle(ws)
        for _ in range(300):
            random.shuffle(rr)
            if all(w.group != r.group for w, r in zip(ws, rr)):
                break
        ties = [self._make_tie(r, w) for w, r in zip(ws, rr)]
        order: list[int] = []
        for k in range(g_count // 2):
            order.extend([k, g_count - 1 - k])
        if g_count % 2:
            order.append(g_count // 2)
        return [ties[i] for i in order]

    def close_step(self) -> str:
        assert self.groups is not None
        kind, data = self.steps[self.step_idx]
        notice = ""
        if kind == "liga":
            if data == self.rounds_count - 1:
                g_count = len(self.groups)
                firsts, seconds = [], []
                for grp in self.groups:
                    ranked = self._sort_group(grp)
                    firsts.append(ranked[0])
                    seconds.append(ranked[1])
                firsts.sort(key=self._sort_key)
                seconds.sort(key=self._sort_key)
                self.ranking = {}
                for k, t in enumerate(firsts):
                    self.ranking[t.name] = k + 1
                for k, t in enumerate(seconds):
                    self.ranking[t.name] = g_count + 1 + k
                rest = sorted(
                    (t for t in self.teams if t.name not in self.ranking),
                    key=self._sort_key,
                )
                for k, t in enumerate(rest):
                    self.ranking[t.name] = 2 * g_count + 1 + k
                self.qualified = firsts + seconds
                self.ties = self._pair_first_ko(firsts, seconds)
                grp = self.group_of(self.user_team)
                pos = self._sort_group(grp).index(self.user_team) + 1
                if self.user_team in self.qualified:
                    place_txt = "primero" if pos == 1 else "segundo"
                    notice = (
                        f"Terminó la fase de grupos. {self.user_team.name} termina {place_txt} "
                        f"del grupo {self.user_team.group} y pasa a {self._first_ko_round_name()}."
                    )
                else:
                    self.user_eliminated = True
                    notice = (
                        f"Terminó la fase de grupos. {self.user_team.name} termina en el puesto "
                        f"{pos} del grupo {self.user_team.group} y queda eliminado."
                    )
        elif kind == "vuelta":
            winners, losers = self._winners(), self._losers()
            if data == 8:
                winners = [winners[0], winners[3], winners[1], winners[2]]
            notice = self._round_notice(losers)
            self.ties = self._next_round_ties(winners)
            if data == 4:
                notice = (
                    f"{notice} La final se juega en {self.final_venue[0]}, "
                    f"ciudad de {self.final_venue[1]}, en campo neutral."
                ).strip()
        elif kind == "unico":
            return self._finish_final()
        self.step_idx += 1
        self._prepare_step()
        return notice

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GroupCup:
        teams = [Team.from_dict(t) for t in data["teams"]]
        by_name = {t.name: t for t in teams}
        inst = cls(None, {t.team_id or t.name: t for t in teams}, by_name[data["user_team"]], _skip_init=True)
        inst._restore_common(data, by_name)
        return inst


class CopaLibertadores(GroupCup):
    KEY = "libertadores"
    TITLE = "Copa Libertadores"
    FINAL_VENUE = ("Estadio Centenario", "Montevideo")


class CopaSudamericana(GroupCup):
    KEY = "sudamericana"
    TITLE = "Copa Sudamericana"
    FINAL_VENUE = ("Estadio Defensores del Chaco", "Asunción")


class CopaInteramericana(GroupCup):
    KEY = "interamericana"
    TITLE = "Copa Interamericana"
    FINAL_VENUE = ("Hard Rock Stadium", "Miami")


class CopaPersonalizada(GroupCup):
    """Custom club cup: groups of four with ONE round-robin (3 matches) and an optional host.

    `host` is {"pais": str, "estadios": [[stadium, city], ...], "final": [stadium, city]}: every
    match is then played in the stadiums of that country (neutral for both clubs) and the
    final in the chosen one. Without a host each match is played in the first club's stadium.
    """

    KEY = "copa_personalizada"
    TITLE = "Copa personalizada"
    GROUP_ROUNDS = 3
    FINAL_VENUE = ("Wembley Stadium", "Londres")

    def __init__(
        self,
        data: dict[str, Any] | None,
        teams_by_id: dict[str, Team],
        user_team: Team,
        _skip_init: bool = False,
        host: dict[str, Any] | None = None,
    ) -> None:
        self.host: dict[str, Any] | None = self._clean_host(host)
        super().__init__(data, teams_by_id, user_team, _skip_init)
        if self.host and not _skip_init:
            self.final_venue = (self.host["final"][0], self.host["final"][1])

    @staticmethod
    def _clean_host(host: dict[str, Any] | None) -> dict[str, Any] | None:
        if not host or not host.get("estadios"):
            return None
        stadiums = [[str(n), str(c)] for n, c in host["estadios"]]
        final = host.get("final") or stadiums[0]
        return {"pais": str(host.get("pais", "")), "estadios": stadiums, "final": [str(final[0]), str(final[1])]}

    def _host_venue(self, step: int, idx: int) -> tuple[str, str] | None:
        if not self.host:
            return None
        stadiums = self.host["estadios"]
        name, city = stadiums[(idx + step * 2) % len(stadiums)]
        return name, city

    def venue(self, idx: int, venue_lookup: VenueLookup) -> tuple[str, str] | None:
        if self.host and self.step_type() != "unico":
            return self._host_venue(self.step_idx, idx)
        return super().venue(idx, venue_lookup)

    def _calendar_venue(
        self, round_idx: int, pair_idx: int, home: Team, venue_lookup: VenueLookup
    ) -> tuple[str, str] | None:
        return self._host_venue(round_idx, pair_idx) or super()._calendar_venue(
            round_idx, pair_idx, home, venue_lookup
        )

    def to_dict(self) -> dict[str, Any]:
        data = super().to_dict()
        if self.host:
            data["sede"] = self.host
        return data

    def _restore_common(self, data: dict[str, Any], by_name: dict[str, Team]) -> None:
        super()._restore_common(data, by_name)
        self.host = self._clean_host(data.get("sede"))


class LigaMX(ClubTournament):
    """Liga MX Apertura 2026: 18 clubs, 17 rounds, 8-team Liguilla with table-seed advantage."""

    KEY = "ligamx"
    TITLE = "Liga MX"
    LEAGUE_PHASE_LABEL = "la fase regular"
    ROUND_NAMES = {
        8: "Cuartos de final de la liguilla",
        4: "Semifinales de la liguilla",
        2: "La gran final",
    }

    def __init__(
        self,
        data: dict[str, Any] | None,
        teams_by_id: dict[str, Team],
        user_team: Team,
        _skip_init: bool = False,
    ) -> None:
        self._init_club_base(list(teams_by_id.values()), user_team)
        self.groups = [self.teams]
        self.rounds_count = len(self.teams) - 1
        self.qualify_count = 8
        if not _skip_init:
            self.schedule = self._build_mx_schedule()
            self.steps = [("liga", k) for k in range(self.rounds_count)]
            for rnd_size in (8, 4, 2):
                self.steps.append(("ida", rnd_size))
                self.steps.append(("vuelta", rnd_size))
            self._prepare_step()

    def _build_mx_schedule(self) -> list[list[tuple[Team, Team]]]:
        best: list[list[tuple[Team, Team]]] = []
        best_score: tuple[int, int] | None = None
        for _ in range(120):
            eq = list(self.teams)
            random.shuffle(eq)
            n = len(eq)
            rot = eq[1:]
            idx_map = {t.name: i for i, t in enumerate(rot)}
            cal: list[list[tuple[Team, Team]]] = []
            for _r in range(n - 1):
                row = [eq[0]] + rot
                pairs: list[tuple[Team, Team]] = []
                for k in range(n // 2):
                    a, b = row[k], row[n - 1 - k]
                    if k == 0:
                        if idx_map[b.name] % 2 == 1:
                            a, b = b, a
                    else:
                        u, v = idx_map[a.name], idx_map[b.name]
                        if ((u + v) % 2 == 0) != (u < v):
                            a, b = b, a
                    pairs.append((a, b))
                cal.append(pairs)
                rot = [rot[-1]] + rot[:-1]
            worst, breaks = 0, 0
            for t in eq:
                seq = []
                for pairs in cal:
                    for a, b in pairs:
                        if a is t:
                            seq.append("l")
                        elif b is t:
                            seq.append("v")
                run = 1
                for x in range(1, len(seq)):
                    run = run + 1 if seq[x] == seq[x - 1] else 1
                    worst = max(worst, run)
                    if run >= 3:
                        breaks += 1
            score = (worst, breaks)
            if best_score is None or score < best_score:
                best, best_score = cal, score
        for pairs in best:
            random.shuffle(pairs)
        return best

    def zone_label(self, rank: int, finished: bool) -> str:
        if rank <= 8:
            return "Clasificado a la liguilla" if finished else "En zona de liguilla"
        return "Fuera de la liguilla" if finished else "Fuera de la zona"

    def position_text(self) -> str:
        rank, row = self.user_position()
        zone = (
            "Estás en zona de liguilla."
            if rank <= 8
            else "Estás fuera de la zona de liguilla. Hay que llegar al puesto 8."
        )
        return (
            f"{self.user_team.name} va en el puesto {rank} de {len(self.teams)}, "
            f"con {row['pts']} puntos en {row['pj']} partidos, "
            f"diferencia de goles {row['gf'] - row['gc']:+d}. {zone}"
        )

    def _next_round_ties(self, winners: list[Team]) -> list[dict[str, Any]]:
        ranked = sorted(winners, key=lambda t: self.ranking[t.name])
        n = len(ranked)
        return [self._make_tie(ranked[n - 1 - k], ranked[k]) for k in range(n // 2)]

    def tie_winner(self, tie: dict[str, Any]) -> Team:
        if tie["forzado"] is not None:
            return tie["forzado"]
        gx, gy = self.tie_aggregate(tie)
        if gx != gy:
            return tie["x"] if gx > gy else tie["y"]
        if tie.get("fin"):
            if tie["pen"]:
                return tie["x"] if tie["pen"][0] > tie["pen"][1] else tie["y"]
            return random.choice((tie["x"], tie["y"]))
        return tie["y"]

    def tie_reason(self, tie: dict[str, Any]) -> str:
        if tie["forzado"] is not None:
            return "por abandono"
        gx, gy = self.tie_aggregate(tie)
        if gx != gy:
            return "por el global"
        if tie.get("fin"):
            return "en los penales"
        return "por estar mejor ubicado en la tabla"

    def match_kwargs(self, idx: int, first_team: Team) -> dict[str, Any]:
        kwargs = NationsLeague.match_kwargs(self, idx, first_team)
        if kwargs:
            kwargs["no_extra_time"] = False
            tie = self.ties[idx]
            if not tie.get("fin"):
                kwargs["table_advantage"] = 0 if first_team is tie["y"] else 1
        return kwargs

    def close_step(self) -> str:
        kind, data = self.steps[self.step_idx]
        notice = ""
        if kind == "liga":
            if data == self.rounds_count - 1:
                order = self.standings()
                self.ranking = {t.name: k + 1 for k, t in enumerate(order)}
                self.qualified = order[:8]
                self.ties = self._build_initial_ties(self.qualified)
                pos = self.ranking[self.user_team.name]
                if self.user_team in self.qualified:
                    notice = (
                        f"Terminó la fase regular. {self.user_team.name} termina en el puesto "
                        f"{pos} y pasa directo a los cuartos de final de la liguilla."
                    )
                else:
                    self.user_eliminated = True
                    notice = (
                        f"Terminó la fase regular. {self.user_team.name} termina en el puesto "
                        f"{pos} y queda fuera de la liguilla."
                    )
        elif kind == "vuelta":
            winners, losers = self._winners(), self._losers()
            if data == 2:
                return self._finish_final()
            notice = self._round_notice(losers)
            self.ties = self._next_round_ties(winners)
            if data == 4:
                for tie in self.ties:
                    tie["fin"] = True
                notice = f"{notice} Empieza la final a ida y vuelta.".strip()
        self.step_idx += 1
        self._prepare_step()
        return notice

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LigaMX:
        teams = [Team.from_dict(t) for t in data["teams"]]
        by_name = {t.name: t for t in teams}
        inst = cls(None, {t.team_id or t.name: t for t in teams}, by_name[data["user_team"]], _skip_init=True)
        inst._restore_common(data, by_name)
        return inst


class DoubleRoundRobin(LigaMX):
    """Shared league schedule with a return match for every pairing."""

    LEAGUE_PHASE_LABEL = "la temporada"
    ROUND_NAMES: dict[Any, str] = {}

    def __init__(
        self,
        data: dict[str, Any] | None,
        teams_by_id: dict[str, Team],
        user_team: Team,
        _skip_init: bool = False,
    ) -> None:
        self._init_club_base(list(teams_by_id.values()), user_team)
        self.groups = [self.teams]
        self.rounds_count = 2 * (len(self.teams) - 1)
        self.qualify_count = 0
        if not _skip_init:
            first_half = self._build_mx_schedule()
            second_half = [[(b, a) for a, b in rnd] for rnd in first_half]
            self.schedule = first_half + second_half
            self.steps = [("liga", k) for k in range(self.rounds_count)]
            self._prepare_step()

    def phase_name(self) -> str:
        kind, data = self.steps[self.step_idx]
        if kind != "liga":
            return super().phase_name()
        return f"Jornada {data + 1} de {self.rounds_count}"

    def position_text(self) -> str:
        rank, row = self.user_position()
        zone = self.zone_label(rank, False)
        zone_txt = f" {zone}." if zone else ""
        return (
            f"{self.user_team.name} va en el puesto {rank} de {len(self.teams)}, "
            f"con {row['pts']} puntos en {row['pj']} partidos, "
            f"diferencia de goles {row['gf'] - row['gc']:+d}.{zone_txt}"
        )

    def close_step(self) -> str:
        _, data = self.steps[self.step_idx]
        if data == self.rounds_count - 1:
            order = self.standings()
            self.ranking = {t.name: k + 1 for k, t in enumerate(order)}
            self.champion, self.runner_up = order[0], order[1]
            pos = self.ranking[self.user_team.name]
            return (
                f"Terminó la temporada. {self.user_team.name} termina en el puesto {pos}. "
                f"{self.champion.name} es el campeón de la {self.TITLE}."
            )
        self.step_idx += 1
        self._prepare_step()
        return ""


class LaLiga(DoubleRoundRobin):
    """LaLiga 2026-27: 20 clubs, 38 matchdays, no playoffs."""

    KEY = "laliga"
    TITLE = "LaLiga"

    def _sort_group(self, grp: list[Team]) -> list[Team]:
        order = super()._sort_group(grp)
        if any(self.table[team.name]["pj"] < self.rounds_count for team in grp):
            return order

        final_order: list[Team] = []
        for _, group in groupby(order, key=lambda team: self.table[team.name]["pts"]):
            final_order.extend(self._break_points_tie(list(group)))
        return final_order

    def _break_points_tie(self, tied: list[Team]) -> list[Team]:
        if len(tied) < 2:
            return tied

        points = dict.fromkeys((team.name for team in tied), 0)
        goal_difference = points.copy()
        for _, home, away, home_goals, away_goals, _ in self.history:
            if home.name not in points or away.name not in points:
                continue
            goal_difference[home.name] += home_goals - away_goals
            goal_difference[away.name] += away_goals - home_goals
            points[home.name] += 3 if home_goals > away_goals else int(home_goals == away_goals)
            points[away.name] += 3 if away_goals > home_goals else int(home_goals == away_goals)

        if len(tied) > 2 and len(set(points.values())) > 1:
            def direct_points(team: Team) -> int:
                return points[team.name]

            order = sorted(tied, key=direct_points, reverse=True)
            return [
                team
                for _, group in groupby(order, key=direct_points)
                for team in self._break_points_tie(list(group))
            ]
        return sorted(tied, key=lambda team: (-goal_difference[team.name], self._sort_key(team)))

    def zone_label(self, rank: int, finished: bool) -> str:
        if rank <= 4:
            return "Zona base de Liga de Campeones"
        if rank == 5:
            return "Zona base de Liga Europa"
        if rank == 6:
            return "Zona base de Conference League"
        if rank > len(self.teams) - 3:
            return "Desciende a Segunda División" if finished else "Zona de descenso"
        return ""

    def final_summary_lines(self) -> list[str]:
        if self.champion is None:
            return []
        clubs = [team.name for team in self.standings()]
        return [
            f"Zona base de Liga de Campeones: {', '.join(clubs[:4])}.",
            f"Zona base de Liga Europa: {clubs[4]}.",
            f"Zona base de Conference League: {clubs[5]}.",
            f"Descenso a Segunda División: {', '.join(clubs[-3:])}.",
        ]


class PremierLeague(DoubleRoundRobin):
    """Premier League 2026-27: 20 clubs, 38 matchdays, no playoffs."""

    KEY = "premier"
    TITLE = "Premier League"

    def zone_label(self, rank: int, finished: bool) -> str:
        if rank <= 5:
            return "Zona de Liga de Campeones"
        if rank <= 7:
            return "Zona de Liga Europa y Conference"
        if rank > len(self.teams) - 3:
            return "Zona de descenso"
        return ""


class LigaArgentina(DoubleRoundRobin):
    """Liga Profesional Argentina: 20 clubs, double round-robin (38 matchdays), no playoffs."""

    KEY = "liga_argentina"
    TITLE = "Liga Profesional Argentina"

    def zone_label(self, rank: int, finished: bool) -> str:
        n = len(self.teams)
        if rank <= 4:
            return "Zona de Copa Libertadores"
        if rank <= 9:
            return "Zona de Copa Sudamericana"
        if rank > n - 2:
            return "Zona de descenso"
        return ""


class LigaBolivia(DoubleRoundRobin):
    """División Profesional de Bolivia 2026: 16 clubs, double round-robin (30 matchdays), no playoffs.

    The champion is the club with the most points after the last matchday. No qualification
    or relegation zones are announced because the data file does not define any.
    """

    KEY = "liga_bolivia"
    TITLE = "División Profesional de Bolivia"


class Liga1Peru(LigaMX):
    """Liga 1 de Perú 2026: 18 clubs, Apertura (17) + Clausura (17, local/visita invertidos),
    tabla acumulada y playoffs por el título entre ganadores de torneo y mejores del acumulado."""

    KEY = "liga1"
    TITLE = "Liga 1 de Perú"
    LEAGUE_PHASE_LABEL = "la fase regular"
    ROUND_NAMES: dict[Any, str] = {
        4: "Semifinales del playoff por el título",
        2: "Final del campeonato",
    }

    def __init__(
        self,
        data: dict[str, Any] | None,
        teams_by_id: dict[str, Team],
        user_team: Team,
        _skip_init: bool = False,
    ) -> None:
        self._init_club_base(list(teams_by_id.values()), user_team)
        self.groups = [self.teams]
        self.rounds_count = 2 * (len(self.teams) - 1)
        self.qualify_count = 4
        self.apertura_winner: str | None = None
        self.clausura_winner: str | None = None
        self.apertura_snapshot: dict[str, dict[str, int]] = {}
        self.bye_team: str | None = None
        if not _skip_init:
            first_half = self._build_mx_schedule()
            second_half = [[(b, a) for a, b in rnd] for rnd in first_half]
            self.schedule = first_half + second_half
            self.steps = [("liga", k) for k in range(self.rounds_count)]
            self._prepare_step()

    def phase_name(self) -> str:
        kind, data = self.steps[self.step_idx]
        if kind == "liga":
            half = self.rounds_count // 2
            if data < half:
                return f"Torneo Apertura, fecha {data + 1} de {half}"
            return f"Torneo Clausura, fecha {data - half + 1} de {half}"
        name = self.ROUND_NAMES[data]
        leg = "ida" if kind == "ida" else "vuelta"
        return f"{name}, partido de {leg}"

    def zone_label(self, rank: int, finished: bool) -> str:
        n = len(self.teams)
        if rank <= 2:
            return "Zona de playoff y Copa Libertadores"
        if rank <= 6:
            return "Zona de Copa Sudamericana"
        if rank > n - 2:
            return "Zona de descenso"
        return ""

    def position_text(self) -> str:
        rank, row = self.user_position()
        zone = self.zone_label(rank, False)
        zone_txt = f" {zone}." if zone else ""
        return (
            f"{self.user_team.name} va en el puesto {rank} de {len(self.teams)} "
            f"en la tabla acumulada, con {row['pts']} puntos en {row['pj']} partidos, "
            f"diferencia de goles {row['gf'] - row['gc']:+d}.{zone_txt}"
        )

    def _clausura_order(self) -> list[Team]:
        snap = self.apertura_snapshot

        def key(team: Team) -> tuple[int, int, int, int, float]:
            row, base = self.table[team.name], snap[team.name]
            pts = row["pts"] - base["pts"]
            gf = row["gf"] - base["gf"]
            gc = row["gc"] - base["gc"]
            return (-pts, -(gf - gc), -gf, row.get("fp", 0), self.tiebreaker_rnd[team.name])

        return sorted(self.teams, key=key)

    def _by_name(self, name: str) -> Team:
        return next(t for t in self.teams if t.name == name)

    def _fin_tie(self, a: Team, b: Team) -> dict[str, Any]:
        """Two-legged tie: better aggregate-table team plays the second leg at home."""
        lower, higher = (a, b) if self.ranking[a.name] > self.ranking[b.name] else (b, a)
        tie = self._make_tie(lower, higher)
        tie["fin"] = True
        return tie

    def _begin_playoffs(self, agg: list[Team]) -> str:
        """Decide the playoff bracket once the 34 matchdays are over."""
        ap = self._by_name(self.apertura_winner or agg[0].name)
        cl = self._by_name(self.clausura_winner or agg[0].name)
        user = self.user_team

        if ap.name == cl.name:
            self.champion = ap
            self.runner_up = agg[1] if agg[0].name == ap.name else agg[0]
            return (
                f"Terminó la fase regular. {ap.name} ganó el Apertura y el Clausura y es "
                f"el campeón de la {self.TITLE} sin necesidad de playoffs."
            )

        winners = [w for w in (ap, cl) if self.ranking[w.name] <= 8]
        top2 = {t.name for t in agg[:2]}
        non_winners = [t for t in agg if t.name not in (ap.name, cl.name)]
        bye = [w for w in winners if w.name in top2]
        sizes: list[int]

        if len(bye) == 2:
            self.ties = [self._fin_tie(ap, cl)]
            sizes = [2]
            text = "Los dos ganadores de torneo también lideran el acumulado y van directo a la final."
        elif len(bye) == 1:
            bye_team = bye[0]
            other = [w for w in winners if w.name != bye_team.name]
            opp_pool = non_winners[:2]
            first = opp_pool[0]
            second = other[0] if other else opp_pool[1]
            self.bye_team = bye_team.name
            self.ties = [self._fin_tie(first, second)]
            sizes = [4, 2]
            text = f"{bye_team.name} pasa directo a la final. Hay una semifinal."
        else:
            qual = list(winners)
            for t in non_winners:
                if len(qual) >= 4:
                    break
                qual.append(t)
            qual.sort(key=lambda t: self.ranking[t.name])
            self.ties = [self._fin_tie(qual[3], qual[0]), self._fin_tie(qual[2], qual[1])]
            sizes = [4, 2]
            text = "Hay dos semifinales a ida y vuelta."

        for size in sizes:
            self.steps.append(("ida", size))
            self.steps.append(("vuelta", size))

        in_playoff = {t.name for tie in self.ties for t in (tie["x"], tie["y"])}
        if self.bye_team:
            in_playoff.add(self.bye_team)
        if user.name not in in_playoff:
            self.user_eliminated = True
            tail = f"{user.name} queda fuera de los playoffs por el título."
        else:
            tail = f"{user.name} está en los playoffs por el título."
        return (
            f"Terminó la fase regular. {ap.name} ganó el Apertura y {cl.name} el Clausura. "
            f"{text} {tail}"
        )

    def match_kwargs(self, idx: int, first_team: Team) -> dict[str, Any]:
        kwargs = NationsLeague.match_kwargs(self, idx, first_team)
        if kwargs:
            kwargs["no_extra_time"] = False
        return kwargs

    def _next_round_ties(self, winners: list[Team]) -> list[dict[str, Any]]:
        contenders = list(winners)
        if self.bye_team:
            contenders.append(self._by_name(self.bye_team))
        a, b = contenders[0], contenders[1]
        return [self._fin_tie(a, b)]

    def close_step(self) -> str:
        kind, data = self.steps[self.step_idx]
        notice = ""
        half = self.rounds_count // 2
        if kind == "liga":
            if data == half - 1:
                order = self.standings()
                self.apertura_winner = order[0].name
                self.apertura_snapshot = {k: dict(v) for k, v in self.table.items()}
                pos = order.index(self.user_team) + 1
                notice = (
                    f"Terminó el Torneo Apertura. {order[0].name} es el campeón del Apertura. "
                    f"{self.user_team.name} lo termina en el puesto {pos}. "
                    "Empieza el Clausura con los mismos rivales y las localías invertidas."
                )
            elif data == self.rounds_count - 1:
                agg = self.standings()
                self.ranking = {t.name: k + 1 for k, t in enumerate(agg)}
                self.clausura_winner = self._clausura_order()[0].name
                notice = self._begin_playoffs(agg)
                if self.champion is not None:
                    return notice
        elif kind == "vuelta":
            winners, losers = self._winners(), self._losers()
            if data == 2:
                return self._finish_final()
            notice = self._round_notice(losers)
            self.ties = self._next_round_ties(winners)
            notice = f"{notice} Empieza la final a ida y vuelta.".strip()
        self.step_idx += 1
        self._prepare_step()
        return notice

    def to_dict(self) -> dict[str, Any]:
        out = super().to_dict()
        out.update(
            {
                "apertura_winner": self.apertura_winner,
                "clausura_winner": self.clausura_winner,
                "apertura_snapshot": self.apertura_snapshot,
                "bye_team": self.bye_team,
            }
        )
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Liga1Peru:
        inst = super().from_dict(data)
        inst.apertura_winner = data.get("apertura_winner")
        inst.clausura_winner = data.get("clausura_winner")
        inst.apertura_snapshot = data.get("apertura_snapshot", {})
        inst.bye_team = data.get("bye_team")
        return inst


class LigaProEcuador(LigaMX):
    """LigaPro Serie A de Ecuador 2026: 16 clubs and two stages.

    The initial stage is a 30-matchday double round-robin. Every club then keeps its
    full tally and is split into three tables that play on: a six-club hexagonal for
    the title and the Libertadores places, a four-club cuadrangular for the last
    Sudamericana place, and a six-club hexagonal for the relegation fight, where the
    bottom two go down.
    """

    KEY = "liga_pro_ecuador"
    TITLE = "LigaPro de Ecuador"
    LEAGUE_PHASE_LABEL = "la temporada"
    ROUND_NAMES: dict[Any, str] = {}

    INITIAL_ROUNDS = 30
    FINAL_ROUNDS = 10
    TITLE_SIZE = 6
    CUAD_SIZE = 4
    # The cuadrangular plays its six matchdays spread inside the ten-week final stage.
    CUAD_SLOTS = (0, 1, 3, 4, 6, 8)

    def __init__(
        self,
        data: dict[str, Any] | None,
        teams_by_id: dict[str, Team],
        user_team: Team,
        _skip_init: bool = False,
    ) -> None:
        self._init_club_base(list(teams_by_id.values()), user_team)
        self.groups = [self.teams]
        self.rounds_count = self.INITIAL_ROUNDS
        self.qualify_count = self.TITLE_SIZE
        self.final_phase = False
        self.descended: list[str] = []
        if not _skip_init:
            first_half = self._build_mx_schedule()
            second_half = [[(b, a) for a, b in rnd] for rnd in first_half]
            self.schedule = first_half + second_half
            self.steps = [("liga", k) for k in range(self.INITIAL_ROUNDS)]
            self._prepare_step()

    # ------------------------------------------------------- Final stage setup
    @staticmethod
    def _double_rounds(teams: list[Team]) -> list[list[tuple[Team, Team]]]:
        half = build_circle_schedule(teams, len(teams) - 1)
        return half + [[(b, a) for a, b in rnd] for rnd in half]

    @staticmethod
    def _label_group(grp: list[Team], label: str) -> None:
        for team in grp:
            team.group = label

    def _begin_final_phase(self, order: list[Team]) -> str:
        title = order[: self.TITLE_SIZE]
        cuad = order[self.TITLE_SIZE : self.TITLE_SIZE + self.CUAD_SIZE]
        desc = order[self.TITLE_SIZE + self.CUAD_SIZE :]
        self._label_group(title, "Hexagonal por el título")
        self._label_group(cuad, "Cuadrangular por el cupo a la Sudamericana")
        self._label_group(desc, "Hexagonal del descenso")
        self.groups = [title, cuad, desc]

        title_rounds = self._double_rounds(title)
        cuad_rounds = self._double_rounds(cuad)
        desc_rounds = self._double_rounds(desc)
        merged: list[list[tuple[Team, Team]]] = []
        for k in range(self.FINAL_ROUNDS):
            pairs = list(title_rounds[k]) + list(desc_rounds[k])
            if k in self.CUAD_SLOTS:
                pairs += list(cuad_rounds[self.CUAD_SLOTS.index(k)])
            merged.append(pairs)
        self.schedule.extend(merged)
        self.steps.extend(
            ("liga", self.INITIAL_ROUNDS + k) for k in range(self.FINAL_ROUNDS)
        )
        self.final_phase = True

        pos = self.ranking[self.user_team.name]
        if self.user_team in title:
            tail = (
                f"{self.user_team.name} termina {pos} y juega el hexagonal por el título, "
                "con los puntos que ya tiene."
            )
        elif self.user_team in cuad:
            tail = (
                f"{self.user_team.name} termina {pos} y juega el cuadrangular por el cupo "
                "a la Copa Sudamericana, con los puntos que ya tiene."
            )
        else:
            tail = (
                f"{self.user_team.name} termina {pos} y juega el hexagonal del descenso, "
                "con los puntos que ya tiene."
            )
        return (
            f"Terminó la fase inicial. {title[0].name} la ganó, pero el título se define "
            f"en el hexagonal. {tail}"
        )

    # ------------------------------------------------------- Phases & tables
    def phase_name(self) -> str:
        kind, data = self.steps[self.step_idx]
        if kind != "liga":
            return super().phase_name()
        if data < self.INITIAL_ROUNDS:
            return f"Fase inicial, fecha {data + 1} de {self.INITIAL_ROUNDS}"
        label = self.user_team.group or "Fase final"
        return f"{label}, fecha {data - self.INITIAL_ROUNDS + 1} de {self.FINAL_ROUNDS}"

    def zone_label(self, rank: int, finished: bool) -> str:
        return self._zone_for(self.user_team, rank, finished)

    def _zone_for(self, team: Team, rank: int, finished: bool) -> str:
        if not self.final_phase:
            if rank <= self.TITLE_SIZE:
                return (
                    "Clasificado al hexagonal por el título"
                    if finished
                    else "En zona del hexagonal por el título"
                )
            if rank <= self.TITLE_SIZE + self.CUAD_SIZE:
                return (
                    "Clasificado al cuadrangular"
                    if finished
                    else "En zona del cuadrangular"
                )
            return "En zona del hexagonal del descenso"
        label = team.group or ""
        if label.startswith("Hexagonal por"):
            if rank == 1:
                return "Campeón" if finished else "Líder, pelea el título"
            if rank == 2:
                return "Subcampeón" if finished else "En zona de subcampeonato"
            return "Cupo internacional"
        if label.startswith("Cuadrangular"):
            return (
                "Gana el cupo a la Copa Sudamericana"
                if finished and rank == 1
                else "Pelea el cupo a la Copa Sudamericana"
            )
        if rank > self.TITLE_SIZE - 2:
            return "Desciende a la Serie B" if finished else "Zona de descenso"
        return "Pelea la permanencia"

    def position_text(self) -> str:
        rank, row = self.user_position()
        zone = self.zone_label(rank, False)
        zone_txt = f" {zone}." if zone else ""
        size = len(self.group_of(self.user_team))
        if self.final_phase:
            scope = f"en la tabla del {self.user_team.group}"
        else:
            scope = "en la tabla de la fase inicial"
        return (
            f"{self.user_team.name} va en el puesto {rank} de {size} {scope}, "
            f"con {row['pts']} puntos en {row['pj']} partidos, "
            f"diferencia de goles {row['gf'] - row['gc']:+d}.{zone_txt}"
        )

    def table_lines(self) -> list[str]:
        assert self.groups is not None
        out: list[str] = []
        finished = self.champion is not None
        for grp in self.groups:
            if len(self.groups) > 1:
                out.append(f"{grp[0].group}.")
            for idx, team in enumerate(self._sort_group(grp)):
                row = self.table[team.name]
                mine = ". Es tu equipo" if team is self.user_team else ""
                out.append(
                    f"{idx + 1}. {team.name}, {row['pts']} puntos, {row['pj']} jugados, "
                    f"{row['g']} ganados, {row['e']} empatados, {row['p']} perdidos, "
                    f"goles {row['gf']} a {row['gc']}, "
                    f"diferencia {row['gf'] - row['gc']:+d}, fair play {row.get('fp', 0)}. "
                    f"De local {row.get('lpts', 0)} puntos, de visitante "
                    f"{row.get('vpts', 0)} puntos. "
                    f"{self._zone_for(team, idx + 1, finished)}{mine}"
                )
        return out

    def final_summary_lines(self) -> list[str]:
        if not self.final_phase or not self.groups or len(self.groups) < 3:
            return []
        title, cuad, desc = self.groups
        return [
            f"Campeón: {title[0].name}. Subcampeón: {title[1].name}.",
            "Cupos internacionales del hexagonal por el título: "
            + ", ".join(t.name for t in title[:5])
            + ".",
            f"{cuad[0].name} gana el cupo a la Copa Sudamericana del cuadrangular.",
            f"Descienden a la Serie B {desc[-1].name} y {desc[-2].name}.",
        ]

    # ------------------------------------------------------- Steps
    def close_step(self) -> str:
        kind, data = self.steps[self.step_idx]
        notice = ""
        if kind == "liga" and data == self.INITIAL_ROUNDS - 1:
            order = self.standings()
            self.ranking = {t.name: k + 1 for k, t in enumerate(order)}
            notice = self._begin_final_phase(order)
            self.step_idx += 1
            self._prepare_step()
            return notice
        if kind == "liga" and data == len(self.steps) - 1:
            return self._finish_season()
        self.step_idx += 1
        self._prepare_step()
        return notice

    def _finish_season(self) -> str:
        assert self.groups is not None and len(self.groups) == 3
        self.groups = [self._sort_group(grp) for grp in self.groups]
        title, _, desc = self.groups
        self.champion, self.runner_up = title[0], title[1]
        self.descended = [desc[-1].name, desc[-2].name]
        pos = self.user_position()[0]
        group = self.user_team.group or ""
        return (
            f"Terminó la temporada. {self.user_team.name} termina en el puesto {pos} "
            f"del {group}. {self.champion.name} es el campeón de la {self.TITLE}. "
            f"Subcampeón: {self.runner_up.name}. Descienden {desc[-1].name} y "
            f"{desc[-2].name}."
        )

    def to_dict(self) -> dict[str, Any]:
        out = super().to_dict()
        out.update({"final_phase": self.final_phase, "descended": self.descended})
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LigaProEcuador:
        inst = super().from_dict(data)
        inst.final_phase = bool(data.get("final_phase", False))
        inst.descended = [str(name) for name in data.get("descended", [])]
        return inst
