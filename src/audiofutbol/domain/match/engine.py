"""MatchEngine orchestrator: 2D stereo field, individual duels, rich block defense, tactics & AI."""

from __future__ import annotations

import random
import time
from typing import Callable

from audiofutbol.domain.match.balance import (
    BLOCK_FORCE_WIDE, BLOCK_PUSH_BACK, BLOCK_SOLIDITY_STEP, BLOCK_STOPS_SHOT, BOX_FOUL_IS_PENALTY,
    block_reach, block_recovery_zone, carry_chance,
    long_pass_chance, short_pass_chance, through_ball_chance,
)
from audiofutbol.domain.match.booth import MatchBooth
from audiofutbol.domain.match.ceremonies import is_final_phase, play_beats, prematch_beats
from audiofutbol.domain.models import pick_captain
from audiofutbol.domain.match.commentary import CommentaryContext, MatchCommentary
from audiofutbol.domain.match.conditional_changes import ConditionalChange
from audiofutbol.domain.match.field_position import KICKOFF
from audiofutbol.domain.match.journal import compute_player_values, match_mvp_line
from audiofutbol.domain.match.morale import MoodAnnouncer, play_edge
from audiofutbol.domain.match.narration import Narrator
from audiofutbol.domain.match.phrases import request_phrase
from audiofutbol.domain.match.pitch import injury_remark, tired_player_warning, TIRED_ON_BAD_PITCH
from audiofutbol.domain.match.ports import HeadlessMatchIO, MatchIO, MatchSettings
from audiofutbol.domain.match.set_pieces import SetPieceResolver
from audiofutbol.domain.match.state import LANE_SIDE_NAME, MatchState
from audiofutbol.domain.match.substitutions import SubstitutionManager
from audiofutbol.domain.match.tactics import TacticsManager
from audiofutbol.domain.match.var import VarSystem
from audiofutbol.domain.models import MatchResult, Player, Team


# Added time is the time actually lost, up to this many minutes (World Cup style).
MAX_ADDED_MINUTES = 15
# Cap for the stoppages of the game itself (goals, substitutions, cards, VAR, time wasting).
NORMAL_ADDED_MINUTES = 8
# Real seconds a live-ball decision may stay open before the wait counts as lost time.
IDLE_GRACE_SECONDS = 30.0


class MatchEngine:
    """Pure football match orchestrator decoupled from Pygame/TTS through MatchIO."""

    def __init__(
        self,
        user_team: Team,
        rival_team: Team,
        io: MatchIO | None = None,
        settings: MatchSettings | None = None,
        knockout: bool = False,
        auto: bool = False,
        title: str = "Partido",
        max_substitutions: int | None = None,
        first_leg: tuple[int, int] | None = None,
        home_index: int | None = None,
        away_goals_rule: bool = True,
        no_extra_time: bool = False,
        stadium: str | None = None,
        table_advantage: int | None = None,
        attendance: tuple[str, float] | None = None,
        rng: random.Random | None = None,
        prematch_menu: bool = True,
        yellow_card_limit: int = 2,
        commentary_context: CommentaryContext | None = None,
        initial_fatigue: tuple[dict[str, float], dict[str, float]] | None = None,
        planned_changes: list[ConditionalChange] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.prematch_menu = prematch_menu
        self._clock: Callable[[], float] = clock or time.monotonic
        self.io: MatchIO = io or HeadlessMatchIO(rng=rng)
        self.state = MatchState(
            user_team=user_team,
            rival_team=rival_team,
            settings=settings or MatchSettings(),
            knockout=knockout,
            auto=auto,
            title=title,
            max_substitutions=max_substitutions,
            first_leg=first_leg,
            home_index=home_index,
            away_goals_rule=away_goals_rule,
            no_extra_time=no_extra_time,
            stadium=stadium,
            table_advantage=table_advantage,
            attendance=attendance,
            rng=rng,
            yellow_card_limit=yellow_card_limit,
        )
        self.narrator = Narrator(self.state.rng)
        self.mood_announcer = MoodAnnouncer()
        self.commentary = MatchCommentary(self.state, self._speak, commentary_context)
        if commentary_context is not None and commentary_context.home_index is not None:
            self.state.user_is_home = commentary_context.home_index == 0
        elif commentary_context is not None:
            self.state.user_is_home = False  # neutral ground: nobody is at home
        self.booth = MatchBooth(
            self.state, self._speak_as, self.commentary,
            enabled=self.state.settings.booth_enabled,
        )
        self.var = VarSystem(self.state, self.io, self._crowd_react)
        self.set_pieces = SetPieceResolver(
            self.state, self.io, self.var, self._choose, self._crowd_react, self.commentary
        )
        self.subs = SubstitutionManager(
            self.state, self.io, self._crowd_react, self.set_pieces.give_card
        )
        self.subs.planned = list(planned_changes or [])
        if initial_fatigue is not None:
            self.state.enable_workload(initial_fatigue)
        self.set_pieces.on_goalkeeper_sent_off = self.subs.handle_goalkeeper_sent_off
        self.set_pieces.on_stoppage = self.subs.process_pending_substitution
        self.tactics = TacticsManager(
            self.state, self.io, self.build_shortcuts, self._speak
        )
        self.tactics.edit_planned_changes = self.subs.edit_plan

    def _speak(self, text: str, interrupt: bool = False) -> None:
        if not self.state.muted:
            self.io.speak(text, interrupt=interrupt)

    def _speak_as(self, role: str, text: str) -> None:
        """Booth line by relator or analista, with its own voice when the IO has one."""
        speak_voice = getattr(self.io, "speak_voice", None)
        if speak_voice is None:
            self._speak(f"{role}: {text}")
        elif not self.state.muted:
            speak_voice(role, text)

    def _sfx(self, event: str, pan: float | None = None) -> None:
        if not self.state.muted:
            self.io.play_sfx(event, pan=pan)

    def _crowd_react(self, event: str, boost: float = 1.0) -> None:
        if self.state.muted or self.state.settings.crowd_volume <= 0:
            return
        self.io.play_sfx(
            event,
            pan=self.state.rng.uniform(-0.5, 0.5),
            volume=min(1.15, max(0.35, boost * 0.65)),
        )

    def _crowd_boo_rival(self, zone: int) -> None:
        if self.state.muted or self.state.settings.crowd_volume <= 0:
            return
        if self.state.roll((0.75 if zone >= 2 else 0.40) / self.state.factor):
            self.io.play_sfx(
                "abucheo",
                pan=self.state.stereo_pan(0.25),
                volume=0.75,
            )

    def _rival_aggression(self) -> float:
        """Adaptive AI urgency based on score, clock, knockout context, morale, and match heat."""
        if self.state.total_turns <= 0:
            return 0.0
        progress = self.state.turn / float(self.state.total_turns)
        score = (
            self.state.aggregate()
            if self.state.first_leg is not None
            else self.state.goals
        )
        diff = score[1] - score[0]
        urg = 0.0
        if diff < 0:
            urg += 0.08 + (0.10 if progress >= 0.65 else 0.0) + (0.05 if self.state.knockout else 0.0)
        elif diff > 0:
            urg -= 0.06 if progress >= 0.72 else 0.02
        elif self.state.knockout and progress >= 0.75:
            urg += 0.05

        mood = self.state.mood_state[1]
        if mood in ("euforico", "confiado"):
            urg += 0.04
        elif mood in ("ansioso", "frustrado", "caliente", "desesperado"):
            urg += 0.06
        urg += 0.12 * self.state.desperation(1)
        return max(-0.14, min(0.30, urg))

    def _update_rival_context_and_tension(self) -> None:
        """Evolve rival tactical posture and announce match heat milestones when fouls pile up."""
        self.state.update_moods()

        # Announce escalating physical aggression when fouls accumulate
        if self.state.tension >= 65 and self.state.tension_stage_announced < 2:
            self.state.tension_stage_announced = 2
            self._crowd_react("abucheo", 1.3)
            self._speak(self.narrator.say("tension_boiling"))
            self.state.add_highlight("El partido se volvió muy caliente y agresivo por las reiteradas faltas.")
        elif self.state.tension >= 35 and self.state.tension_stage_announced < 1:
            self.state.tension_stage_announced = 1
            self._speak(self.narrator.say("tension_rising"))

        # Adaptive rival tactical posture
        if self.state.total_turns <= 0:
            return
        progress = self.state.turn / float(self.state.total_turns)
        score = (
            self.state.aggregate()
            if self.state.first_leg is not None
            else self.state.goals
        )
        diff = score[1] - score[0]
        desired = self.state.rival_tactic
        if diff < 0 and (progress >= 0.52 or self.state.mood_state[1] in ("ansioso", "frustrado")):
            if desired != "muy_ofensivo":
                desired = "ofensivo"
        elif diff > 0 and progress >= 0.70 and self.state.red_cards[1] >= self.state.red_cards[0]:
            if desired != "muy_defensivo":
                desired = "defensivo"
        elif diff == 0 and progress < 0.75 and self.state.red_cards[1] == 0:
            desired = "equilibrado"

        if desired != self.state.rival_tactic:
            self.state.rival_tactic = desired
            self.state.refresh_ratings()
            tpl_key = {
                "muy_ofensivo": "rival_tactic_offensive",
                "ofensivo": "rival_tactic_offensive",
                "defensivo": "rival_tactic_defensive",
                "muy_defensivo": "rival_tactic_defensive",
                "equilibrado": "rival_tactic_balanced",
            }[desired]
            self._speak(self.narrator.say(tpl_key, rival=self.state.team_name(1)))

    # ------------------------------------------------------- In-match shortcuts
    def build_shortcuts(self) -> dict[str, Callable[[], str | None]]:
        def k_scoreboard() -> None:
            self.io.speak(self.state.scoreboard_text(), interrupt=True)

        def k_time() -> None:
            self.io.speak(f"Minuto {self.state.minute_text()}", interrupt=True)

        def k_possession() -> None:
            carrier = self.state.ensure_ball_carrier()
            if self.state.possession == 0:
                text = (
                    f"Tienes el balón {self.state.place_own(True)}, "
                    f"{self.state.lane_text()}. Lo lleva {carrier.name}."
                )
                marker, _ = self.state.update_marker()
                if marker is not None:
                    text += f" Lo marca {marker.name}, el {self.state.slot_text(marker)}."
                self.io.speak(text, interrupt=True)
            else:
                self.io.speak(
                    f"{self.state.team_name(1)} tiene el balón {self.state.place_rival(True)}, "
                    f"{self.state.lane_text()}. Lo lleva {carrier.name}.",
                    interrupt=True,
                )

        def k_goals() -> None:
            if not self.state.scorers:
                self.io.speak("Todavía no hay goles", interrupt=True)
            else:
                text = ". ".join(
                    f"{p.name}, de {self.state.team_name(i)}, minuto {m}"
                    for i, p, m in self.state.scorers
                )
                self.io.speak(text, interrupt=True)

        def k_cards() -> None:
            if not self.state.cards_log:
                self.io.speak("No hay tarjetas todavía", interrupt=True)
            else:
                text = ". ".join(
                    f"{t} para {n}, de {self.state.team_name(i)}, minuto {m}"
                    for i, n, t, m in self.state.cards_log
                )
                self.io.speak(text, interrupt=True)

        def k_shots() -> None:
            self.io.speak(
                f"{self.state.shots_text(0)} {self.state.shots_text(1)}",
                interrupt=True,
            )

        def k_stats() -> None:
            self.io.speak(
                " ".join(self.state.stats_lines(self.state.snapshot())),
                interrupt=True,
            )

        def k_subs() -> str | None:
            return self.subs.request_substitution()

        def k_lineup() -> str:
            self.subs.read_lineup()
            return "releer"

        def k_time_waste() -> None:
            self.subs.waste_time(0)

        def k_var() -> None:
            if not self.state.var_log:
                self.io.speak("Todavía no hubo revisiones del VAR.", interrupt=True)
            else:
                text = ". ".join(f"Minuto {m}: {t}" for m, t in self.state.var_log)
                self.io.speak(text, interrupt=True)

        def k_tactic() -> str:
            self.tactics.in_match_menu()
            self.io.update_hud(self.state.hud_status())
            return "releer"

        def k_context() -> str:
            lines = self.state.context_lines(self.subs.remaining_subs_text(0))
            self.io.read_lines("Estado del partido", lines)
            return "releer"

        def k_referee() -> None:
            st = self.state
            yellows = sum(1 for _i, _n, t, _m in st.cards_log if t.startswith("amarilla") or t == "segunda amarilla")
            reds = sum(1 for _i, _n, t, _m in st.cards_log if t in ("roja", "segunda amarilla"))
            self.io.speak(st.referee_log.summary(st.referee, yellows, reds), interrupt=True)

        def k_pitch() -> None:
            pitch = self.state.pitch
            text = f"El césped está {pitch.name_es}."
            if pitch.warning:
                text += f" {pitch.warning}"
            self.io.speak(text, interrupt=True)

        def k_mood() -> None:
            self.io.speak(self.state.mood_summary(), interrupt=True)

        def k_star() -> None:
            self.io.speak(
                match_mvp_line(compute_player_values(self.state), live=True), interrupt=True
            )

        def k_help() -> None:
            self.io.speak(
                "Atajos: M marcador. T tiempo. P posesión, lugar exacto del balón, carril y quién te marca. G goles. A tarjetas. "
                "E tiros y tiros a puerta. S estadísticas. "
                "X táctica: esquema, posiciones, cobradores, roles, mentalidad y cambios por situación. "
                "N estado estructurado del partido. H hacer tiempo. V VAR. "
                "I árbitro: cómo es y qué ha sancionado. O estado del césped y riesgo de lesiones. "
                "U ánimo de los dos equipos. J figura del partido hasta ahora. "
                "C pedir cambio al cuarto árbitro (se aplica en la siguiente pausa). L alineación. "
                "En ataque: Q cambio de frente, F pase filtrado, R regate, D disparo, B conducir. "
                "En defensa: 1 presionar, 2 bloque, 3 marcar, 4 contraataque, 5 barrida, 6 falta táctica, 7 fuera de juego. "
                "Historial en cualquier pantalla: coma mensaje anterior, punto siguiente, Shift coma primero, Shift punto último. "
                "Control silencia, F2 repite, Escape pausa.",
                interrupt=True,
            )

        return {
            "m": k_scoreboard,
            "t": k_time,
            "p": k_possession,
            "g": k_goals,
            "a": k_cards,
            "e": k_shots,
            "s": k_stats,
            "c": k_subs,
            "l": k_lineup,
            "h": k_time_waste,
            "v": k_var,
            "x": k_tactic,
            "n": k_context,
            "i": k_referee,
            "o": k_pitch,
            "u": k_mood,
            "j": k_star,
            "f1": k_help,
        }

    def _choose(
        self,
        title: str,
        options: list[str],
        weights: list[int] | None = None,
        quick_keys: dict[str, int] | None = None,
        dead_ball: bool = False,
    ) -> int:
        if self.state.auto:
            if weights:
                return self.state.rng.choices(range(len(options)), weights=weights)[0]
            return self.state.rng.randrange(len(options))

        self.io.update_hud(self.state.hud_status())
        prev_in_play = self.state.ball_in_play
        self.state.ball_in_play = not dead_ball
        try:
            while True:
                asked_at = self._clock()
                idx = self.io.choose(
                    title, options, shortcuts=self.build_shortcuts(), quick_keys=quick_keys
                )
                self._register_idle(self._clock() - asked_at, dead_ball)
                if idx is not None:
                    return idx
                pause_choice = self.io.choose(
                    "Pausa",
                    [
                        "Continuar",
                        "Simular el resto del partido",
                        "Abandonar el partido",
                    ],
                )
                if pause_choice == 1:
                    self.io.speak("Simulando el resto del partido.")
                    self.state.auto = True
                    self.state.muted = True
                    self.state.pending_substitution = False
                    return self.state.rng.randrange(len(options))
                if pause_choice == 2 and self.io.confirm(
                    "¿Seguro que quieres abandonar? Contará como derrota 0 a 3"
                ):
                    self.state.abandoned = True
                    return 0
        finally:
            self.state.ball_in_play = prev_in_play

    def _register_idle(self, waited: float, dead_ball: bool) -> None:
        """Count real time spent on a live-ball decision, without pausing, as lost time.

        The wait inside the pause menu is never measured, and dead-ball decisions (free kicks,
        penalties, corners) are already a stoppage, so only the live-ball wait beyond the grace
        period is added to the time that the referee will make up.
        """
        if dead_ball or self.state.auto or waited <= IDLE_GRACE_SECONDS:
            return
        extra = waited - IDLE_GRACE_SECONDS
        self.state.lost_seconds += extra
        self.state.idle_seconds += extra

    # ------------------------------------------------------- Attack Sub-actions
    def _lose_possession(self, can_foul: bool = True, interceptor: Player | None = None) -> None:
        z = self.state.zone
        self.state.space_bonus = 0.0
        aggr = self.state.aggression_level()
        foul_prob = 0.16 + aggr * 0.16 + (0.05 if self.state.mood_state[1] in ("frustrado", "caliente") else 0.0)
        if can_foul and z >= 1 and self.state.roll(foul_prob):
            self._speak("Te derriban.")
            f_type = "barrida" if (aggr >= 0.50 and self.state.roll(0.32)) else "normal"
            z, edge = self._foul_spot(z)
            self.set_pieces.foul(1, z, f_type, edge=edge)
        else:
            self.state.shift_momentum(-0.7)
            self.state.set_possession(1, min(2, 3 - z), lane=self.state.lane, carrier=interceptor)

    def _foul_spot(self, zone: int) -> tuple[int, bool]:
        """Where a foul suffered in `zone` is taken from: only a few in the box are penalties."""
        if zone >= 3 and not self.state.roll(BOX_FOUL_IS_PENALTY):
            return 2, True
        return zone, False

    def _short_pass(self, z: int, carrier: Player, mid_diff: float) -> None:
        rec = self.state.pick_receiver(0, "corto", exclude=carrier)
        marker = self.state.pick_player(1, {"MED": 3.5, "DEF": 3.0, "DEL": 0.6, "POR": 0.0})
        duel = self.state.duel_advantage(carrier, marker)
        bonus = self.state.space_bonus * 0.5
        self.state.space_bonus = max(0.0, self.state.space_bonus - 0.05)

        if self.state.roll(short_pass_chance(z) + mid_diff * 0.75 + duel * 0.5 + bonus):
            self.state.zone = min(3, z + 1)
            # Subtle lateral ball movement
            if self.state.roll(0.45):
                self.state.lane = self.state.rng.choice((-1, 0, 1))
            self.state.ball_carrier = rec
            self.state.record_pass(0, carrier)
            self._sfx("balon", self.state.stereo_pan())
            if self.state.roll(0.20):
                self.state.space_bonus = min(0.14, self.state.space_bonus + 0.06)
                self.state.shift_momentum(0.8)
                self._crowd_react("ovacion", 1.1)
                self._speak(
                    self.narrator.say(
                        "short_pass_one_two",
                        pas=carrier.name,
                        rec=rec.name,
                        zona=f"{self.state.place_own()}, {self.state.lane_text()}",
                    )
                )
            else:
                self._speak(
                    self.narrator.say(
                        "short_pass_ok",
                        pas=carrier.name,
                        rec=rec.name,
                        zona=f"{self.state.place_own()}, {self.state.lane_text()}",
                    )
                )
        else:
            self.state.interceptions[1] += 1
            self._speak(
                self.narrator.say(
                    "short_pass_cut",
                    def_=marker.name,
                    pas=carrier.name,
                    rec=rec.name,
                    rival=self.state.team_name(1),
                )
            )
            self._lose_possession(can_foul=True, interceptor=marker)
            if self.state.possession == 1:
                self.commentary.turnover(carrier, intercepted_pass=True)

    def _switch_play(self, carrier: Player, mid_diff: float) -> None:
        """Cross-field switch to the opposite wing: stereo pan + disorganizes rival defense."""
        target_lane = -self.state.lane if self.state.lane != 0 else self.state.rng.choice((-1, 1))
        rec = self.state.pick_player(
            0, {"DEL": 3.5, "MED": 3.5, "DEF": 1.2, "POR": 0.0}, exclude=carrier
        )
        marker = self.state.pick_player(1, {"MED": 3.0, "DEF": 3.0, "DEL": 0.5, "POR": 0.0})
        p = (0.72 + mid_diff * 0.65 + self.state.duel_advantage(carrier, marker) * 0.4) * self.state.weather.long_pass_mod

        self._sfx("balon", target_lane * 0.85)
        if self.state.roll(p):
            self.state.lane = target_lane
            self.state.zone = min(3, max(self.state.zone, 2) if self.state.zone >= 1 else 1)
            self.state.ball_carrier = rec
            self.state.record_pass(0, carrier)
            self.state.space_bonus = min(0.18, self.state.space_bonus + 0.12)
            self.state.shift_momentum(0.9)
            self._speak(
                self.narrator.say(
                    "switch_play_ok",
                    pas=carrier.name,
                    rec=rec.name,
                    banda=LANE_SIDE_NAME[target_lane],
                )
            )
        else:
            self.state.interceptions[1] += 1
            self._speak(
                self.narrator.say(
                    "switch_play_cut",
                    pas=carrier.name,
                    def_=marker.name,
                    rival=self.state.team_name(1),
                )
            )
            self.commentary.turnover(carrier, intercepted_pass=True)
            self._lose_possession(can_foul=False, interceptor=marker)

    def _through_ball(self, z: int, carrier: Player, mid_diff: float) -> None:
        rec = self.state.pick_receiver(0, "filtrado", exclude=carrier)
        marker = self.state.pick_player(1, {"DEF": 4.5, "MED": 2.0, "DEL": 0.1, "POR": 0.0})
        self._sfx("balon", self.state.stereo_pan())
        if z >= 1 and self.state.roll(0.13):
            self._sfx("silbato")
            self._speak(
                f"Pase filtrado de {carrier.name} para {rec.name}, pero estaba en fuera de juego."
            )
            self.state.space_bonus = 0.0
            self.state.set_possession(1, 1)
            self.subs.process_pending_substitution("el fuera de juego")
            return

        duel = self.state.duel_advantage(carrier, marker)
        bonus = self.state.space_bonus * 0.7
        self.state.space_bonus = 0.0
        if self.state.roll(through_ball_chance(z) + mid_diff * 0.75 + duel * 0.55 + bonus):
            self.state.zone = min(3, z + 2)
            self.state.lane = 0
            self.state.ball_carrier = rec
            self.state.record_pass(0, carrier)
            self.state.shift_momentum(1.3)
            if self.state.roll(0.24):
                self._crowd_react("ovacion", 2.0)
                self._speak(
                    f"¡Súper pase de {carrier.name} para {rec.name}! Rompe toda la defensa. "
                    f"Ahora {self.state.place_own()}."
                )
                self.state.add_highlight(f"Súper pase de {carrier.name} para {rec.name}.")
                self.state.space_bonus = 0.10
            else:
                self._speak(
                    f"¡Pase filtrado de {carrier.name} para {rec.name}! "
                    f"Ahora {self.state.place_own()}."
                )
        else:
            self.state.interceptions[1] += 1
            self._speak(
                f"El pase filtrado de {carrier.name} hacia {rec.name} es cortado por {marker.name}."
            )
            self.commentary.turnover(carrier, intercepted_pass=True)
            self._lose_possession(can_foul=False, interceptor=marker)

    def _dribble(self, z: int, carrier: Player, att_diff: float) -> None:
        marker = self.state.pick_player(1, {"DEF": 4.0, "MED": 3.0, "DEL": 0.3, "POR": 0.0})
        announced = self.state.current_marker
        if self.state.settings.marker_callouts and announced is not None and announced in self.state.xi[1]:
            marker = announced  # The duel is against the rival who came out to mark.
        self._sfx("regate", self.state.stereo_pan())
        duel = self.state.duel_advantage(carrier, marker)
        bonus = self.state.space_bonus * 0.6
        self.state.space_bonus = max(0.0, self.state.space_bonus - 0.06)

        if self.state.roll(0.47 + att_diff * 0.70 + duel * 0.75 + bonus):
            self.state.dribbles_won[0] += 1
            q = self.state.rng.random()
            if q < 0.15:
                self.state.zone = min(3, z + 2)
                self.state.shift_momentum(1.8)
                self._crowd_react("ovacion", 2.0)
                self._speak(
                    self.narrator.say(
                        "dribble_magic",
                        jug=carrier.name,
                        def_=marker.name,
                        zona=f"{self.state.place_own()}, {self.state.lane_text()}",
                    )
                )
                self.state.add_highlight(f"Regate milagroso de {carrier.name}.")
            elif q < 0.35:
                self.state.zone = min(3, z + 1)
                self.state.shift_momentum(1.1)
                self._crowd_react("ovacion", 1.5)
                self._speak(
                    self.narrator.say(
                        "dribble_skill",
                        jug=carrier.name,
                        def_=marker.name,
                        zona=f"{self.state.place_own()}, {self.state.lane_text()}",
                    )
                )
                self.state.add_highlight(f"Técnica depurada de {carrier.name}.")
            else:
                self.state.zone = min(3, z + 1)
                self.state.shift_momentum(0.6)
                self._speak(
                    self.narrator.say(
                        "dribble_ok",
                        jug=carrier.name,
                        def_=marker.name,
                        zona=f"{self.state.place_own()}, {self.state.lane_text()}",
                    )
                )
            self.state.ball_carrier = carrier
        else:
            self._speak(
                self.narrator.say("dribble_lost", def_=marker.name, jug=carrier.name)
            )
            self._lose_possession(can_foul=True, interceptor=marker)
            if self.state.possession == 1:
                self.commentary.turnover(carrier, dribble=True)

    def _carry_ball(self, z: int, carrier: Player, att_diff: float) -> None:
        marker = self.state.pick_player(1, {"DEF": 3.5, "MED": 3.5, "DEL": 0.4, "POR": 0.0})
        self._sfx("balon", self.state.stereo_pan())
        duel = self.state.duel_advantage(carrier, marker)
        if self.state.roll(carry_chance(z) + att_diff * 0.55 + duel * 0.45 + self.state.space_bonus * 0.5):
            self.state.zone = min(3, z + 1)
            self.state.ball_carrier = carrier
            self.state.shift_momentum(0.4)
            self._speak(
                self.narrator.say(
                    "carry_ok",
                    jug=carrier.name,
                    banda_txt=self.state.lane_text(),
                    zona=self.state.place_own(),
                )
            )
            if self.state.roll(0.16):
                self._crowd_react("ovacion", 1.2)
        elif self.state.roll(0.32):
            self._speak(
                f"¡{carrier.name} es derribado por {marker.name} mientras conduce el balón!"
            )
            z, edge = self._foul_spot(z)
            self.set_pieces.foul(1, z, edge=edge)
        else:
            self._speak(
                self.narrator.say("carry_lost", def_=marker.name, jug=carrier.name)
            )
            self._lose_possession(can_foul=True, interceptor=marker)
            if self.state.possession == 1:
                self.commentary.turnover(carrier, carry=True)

    def _long_pass_to_lone_striker(
        self, carrier: Player, striker: Player, mid_diff: float
    ) -> None:
        self._sfx("balon", self.state.stereo_pan())
        if self.state.roll(0.10):
            self._sfx("silbato")
            self._speak(
                f"El pase largo de {carrier.name} deja a {striker.name} en fuera de juego."
            )
            self.state.set_possession(1, 1)
            self.subs.process_pending_substitution("el fuera de juego")
        elif self.state.roll((0.68 + mid_diff * 0.6) * self.state.weather.long_pass_mod):
            self._crowd_react("ovacion", 1.6)
            self._speak(
                f"¡Gran pase largo de {carrier.name}! {striker.name} controla solo, dentro del área."
            )
            self.state.zone = 3
            self.state.lane = 0
            self.state.ball_carrier = striker
            self.state.record_pass(0, carrier)
            self.state.add_highlight(
                f"Pase largo de {carrier.name} para {striker.name}, que quedó solo frente al portero."
            )
            self.set_pieces.shot(0, 3, mult=1.25, shooter=striker)
        else:
            self._speak(
                f"El pase largo de {carrier.name} para {striker.name} sale muy largo y el portero rival lo recoge."
            )
            self._lose_possession(False)

    def _quiet_attack(self, style: int, carrier: Player) -> None:
        z_txt = f"{self.state.place_own()}, {self.state.lane_text()}"
        rec = self.state.pick_receiver(0, "corto", exclude=carrier)
        marker = self.state.pick_player(1, {"DEF": 3.0, "MED": 3.0, "DEL": 0.4, "POR": 0.0})
        if style == 0:
            self._sfx("balon", self.state.stereo_pan())
            self.state.ball_carrier = rec
            self._speak(
                self.narrator.say("quiet_attack_short", pas=carrier.name, rec=rec.name, zona=z_txt)
            )
        elif style == 1:
            self.state.lane = self.state.rng.choice((-1, 0, 1))
            self.state.ball_carrier = rec
            self.state.record_pass(0, carrier)
            self._sfx("balon", self.state.stereo_pan())
            self._speak(
                self.narrator.say("quiet_attack_long", pas=carrier.name, rec=rec.name, zona=z_txt)
            )
        elif style == 2:
            self._speak(
                self.narrator.say("quiet_attack_dribble", jug=carrier.name, def_=marker.name, zona=z_txt)
            )
        else:
            self._speak(
                self.narrator.say("quiet_attack_carry", jug=carrier.name, zona=z_txt)
            )

    def _attack_turn(self) -> None:
        z = self.state.zone
        carrier = self.state.ensure_ball_carrier(0)
        space_hint = " Tienes espacios abiertos." if self.state.space_bonus >= 0.10 else ""
        marker_hint = ""
        if self.state.settings.marker_callouts and not self.state.auto:
            marker, is_new = self.state.update_marker()
            if marker is not None:
                marker_hint = " " + self.state.marker_text(marker, is_new)
        self._speak(
            f"Minuto {self.state.minute_text()}. Tienes el balón {self.state.place_own()}, "
            f"{self.state.lane_text()}. Lo lleva {carrier.name}.{space_hint}{marker_hint}"
        )
        lone_striker: Player | None = None
        if z in (1, 2) and not self.state.auto and self.state.roll(0.14 / self.state.factor):
            lone_striker = self.state.pick_player(
                0, {"DEL": 6.0, "MED": 1.5, "DEF": 0.0, "POR": 0.0}, exclude=carrier
            )
            self._speak(
                f"¡{lone_striker.name} está solo en el área, frente al portero! "
                "Puedes habilitarlo con un pase largo."
            )

        ops: list[str] = []
        keys: list[str] = []
        weights: list[int] = []

        def add(key: str, label: str, weight: int) -> None:
            keys.append(key)
            ops.append(label)
            weights.append(weight)

        if z == 0:
            add("corto", "Pase corto", 44)
            add("cambio_frente", "Cambio de frente", 18)
            add("largo", "Pase largo", 22)
            add("conducir", "Conducir el balón", 16)
        elif z == 1:
            add("corto", "Pase corto", 36)
            add("cambio_frente", "Cambio de frente", 15)
            add("filtrado", "Pase filtrado", 16)
            add("largo", "Pase largo", 15)
            add("regate", "Regate", 18)
            add("conducir", "Conducir el balón", 18)
        elif z == 2:
            add("corto", "Pase corto", 30)
            add("cambio_frente", "Cambio de frente", 14)
            add("filtrado", "Pase filtrado", 18)
            add("largo", "Pase largo", 10)
            add("regate", "Regate", 18)
            add("disparo", "Disparo de lejos", 20)
            add("conducir", "Conducir el balón", 16)
            if self.state.lane < 0:
                add("centro", "Centro al área desde la izquierda", 18)
            elif self.state.lane > 0:
                add("centro", "Centro al área desde la derecha", 18)
            else:
                add("centro", "Centro al área", 10)
        else:
            add("disparo", "Disparo a puerta", 55)
            add("corto", "Pase corto", 28)
            add("regate", "Regate", 22)
            if self.state.lane < 0:
                add("centro", "Centro al área desde la izquierda", 16)
            elif self.state.lane > 0:
                add("centro", "Centro al área desde la derecha", 16)
            add("chilena", "Intentar una chilena", 3)

        if lone_striker is not None:
            add(
                "solo",
                f"Pase largo a {lone_striker.name}, que está solo frente al portero",
                45,
            )

        quick_map = {
            "q": "cambio_frente",
            "f": "filtrado",
            "r": "regate",
            "d": "disparo",
            "b": "conducir",
        }
        quick_keys = {k: keys.index(act) for k, act in quick_map.items() if act in keys}
        choice = self._choose("¿Qué haces?", ops, weights, quick_keys)
        if self.state.abandoned:
            return
        action = keys[choice]
        # Re-sync ball carrier in case the active player was substituted via 'C' during menu
        carrier = self.state.ensure_ball_carrier(0)
        if lone_striker is not None and (
            lone_striker not in self.state.xi[0] or lone_striker is carrier
        ):
            lone_striker = self.state.pick_player(
                0, {"DEL": 6.0, "MED": 1.5, "DEF": 0.0, "POR": 0.0}, exclude=carrier
            )

        if self.state.roll(0.004 / self.state.factor):
            self.set_pieces.foul(0, 3 - z, "mano")
            return
        if (
            self.state.factor > 1
            and action in ("corto", "largo", "regate", "conducir")
            and not self.state.roll(1.18 / self.state.factor)
        ):
            self._quiet_attack(
                {"corto": 0, "largo": 1, "regate": 2, "conducir": 3}[action],
                carrier,
            )
            return

        if action == "filtrado" and self.state.factor > 1 and not self.state.roll(1.18 / self.state.factor):
            self._sfx("balon", self.state.stereo_pan())
            self._speak(
                f"{carrier.name} busca el pase filtrado, pero no encuentra el hueco y conserva el balón."
            )
            return

        # Mood (rushed or confident) and a poor pitch nudge every pass and dribble of your side.
        flow_edge = play_edge(self.state, 0) - self.state.pitch.ball_edge
        mid_diff = (self.state.rating(0, "mid") - self.state.rating(1, "mid")) / 100.0 + flow_edge
        att_diff = (self.state.rating(0, "att") - self.state.rating(1, "dfn")) / 100.0 + flow_edge

        if action == "corto":
            self._short_pass(z, carrier, mid_diff)
        elif action == "cambio_frente":
            self._switch_play(carrier, mid_diff)
        elif action == "filtrado":
            self._through_ball(z, carrier, mid_diff)
        elif action == "largo":
            if z >= 1 and self.state.roll(0.12):
                self._sfx("silbato")
                self._speak("El pase largo deja al delantero en fuera de juego.")
                self.state.set_possession(1, 1)
                self.subs.process_pending_substitution("el fuera de juego")
            elif self.state.roll(
                (long_pass_chance(z) + (self.state.rating(0, "mid") - self.state.rating(1, "dfn")) / 100.0 * 0.6)
                * self.state.weather.long_pass_mod
            ):
                rec = self.state.pick_receiver(0, "filtrado", exclude=carrier)
                self.state.zone = min(3, z + 2)
                self.state.ball_carrier = rec
                self.state.record_pass(0, carrier)
                self._sfx("balon", self.state.stereo_pan())
                self._speak(
                    f"¡Gran pase largo de {carrier.name} para {rec.name}! "
                    f"Ahora {self.state.place_own()}, {self.state.lane_text()}."
                )
            else:
                self._speak(f"El pase largo de {carrier.name} se pierde.")
                self._lose_possession(False)
        elif action == "regate":
            self._dribble(z, carrier, att_diff)
        elif action == "conducir":
            self._carry_ball(z, carrier, att_diff)
        elif action == "disparo":
            self.set_pieces.shot(0, z, shooter=carrier if carrier.position != "POR" else None)
        elif action == "centro":
            if self.state.lane == 0:
                self.state.lane = self.state.rng.choice((-1, 1))
            side_name = "izquierda" if self.state.lane < 0 else "derecha"
            self.set_pieces.cross(
                0, crosser=self.state.flank_player(0, side_name) or carrier
            )
        elif action == "solo" and lone_striker is not None:
            self._long_pass_to_lone_striker(carrier, lone_striker, mid_diff)
        else:
            self.set_pieces.shot(0, 3, mult=0.55, bicycle=True)

    # ------------------------------------------------------- Defense Sub-actions
    def _rival_dribble(self, carrier: Player) -> None:
        """Rival attempts an individual dribble/gambeta against one of your defenders."""
        defender = self.state.pick_player(
            0, {"DEF": 4.5, "MED": 3.0, "DEL": 0.2, "POR": 0.0}
        )
        self._sfx("regate", self.state.stereo_pan())
        duel = self.state.duel_advantage(carrier, defender)
        if self.state.roll(
            0.42 + duel * 0.75 + self._rival_aggression() * 0.4 + play_edge(self.state, 1)
        ):
            self.state.dribbles_won[1] += 1
            self.state.zone = 3
            self.state.lane = 0 if self.state.roll(0.65) else self.state.lane
            self.state.shift_momentum(-1.2)
            self._speak(
                self.narrator.say(
                    "rival_dribble_win", riv=carrier.name, def_=defender.name
                )
            )
            self.set_pieces.shot(1, 3, mult=1.08, shooter=carrier)
        else:
            msg = self.narrator.say(
                "rival_dribble_fail", riv=carrier.name, def_=defender.name
            )
            self._recover_ball(msg, 1, player=defender, space_bonus=0.08)

    def _rival_through_ball(self, carrier: Player) -> None:
        """Rival attempts a incisive through ball behind your back line."""
        striker = self.state.pick_receiver(1, "filtrado", exclude=carrier)
        defender = self.state.pick_player(
            0, {"DEF": 5.0, "MED": 2.0, "DEL": 0.0, "POR": 0.0}
        )
        self._sfx("balon", self.state.stereo_pan())
        duel = self.state.duel_advantage(carrier, defender)
        if self.state.roll(0.14):
            self._sfx("silbato")
            self._speak(
                f"Pase filtrado de {carrier.name} para {striker.name}, pero el delantero rival estaba en fuera de juego."
            )
            self.state.set_possession(0, 1, carrier=defender)
            self.subs.process_pending_substitution("el fuera de juego")
            return
        if self.state.roll(0.42 + duel * 0.65 + play_edge(self.state, 1)):
            self.state.zone = 3
            self.state.lane = 0
            self.state.ball_carrier = striker
            self.state.record_pass(1, carrier)
            self._speak(
                self.narrator.say(
                    "rival_through_ball_ok", pas=carrier.name, rec=striker.name
                )
            )
            self.set_pieces.shot(1, 3, mult=1.10, shooter=striker)
        else:
            msg = self.narrator.say(
                "rival_through_ball_cut",
                pas=carrier.name,
                rec=striker.name,
                def_=defender.name,
            )
            self._recover_ball(msg, 1, player=defender, space_bonus=0.06)

    def _rival_advance(self, step: int) -> None:
        """Proactive, varied rival offense: shoots, crosses, dribbles, or threads passes."""
        rz = self.state.zone
        rival = self.state.team_name(1)
        carrier = self.state.ensure_ball_carrier(1)
        urgency = self._rival_aggression()
        impatient = self.state.rival_attack_turns >= 2

        # Inside your box (zone 3): ALWAYS finishes — never endless passing!
        if rz >= 3 or rz + step > 3:
            if self.state.roll(0.28):
                self._rival_dribble(carrier)
            else:
                self._speak(f"{carrier.name}, de {rival}, se perfila dentro del área y busca el gol.")
                self.set_pieces.shot(1, 3, shooter=carrier)
            return

        # Dangerous zone 2 (edge of your box): decisive, varied attacking actions!
        if rz == 2:
            style_w = self.state.rival_style.get("weights", {})
            mood = self.state.mood_state[1]
            rush_shot = 14 if mood in ("ansioso", "frustrado", "caliente", "desesperado") else 0
            confident_flair = 8 if mood in ("euforico", "confiado") else 0
            action_weights = [
                ("shot", max(8, 30 + (22 if impatient else 0) + int(urgency * 80) + style_w.get("shot", 0) + rush_shot)),
                ("cross", max(8, (28 if self.state.lane != 0 else 20) + style_w.get("cross", 0))),
                ("dribble", max(8, 22 + (10 if impatient else 0) + style_w.get("dribble", 0) + confident_flair)),
                ("through", max(8, 18 + style_w.get("through", 0) + confident_flair)),
                ("one_two", max(4, (14 if not impatient else 6) + style_w.get("one_two", 0))),
            ]
            names, wts = zip(*action_weights)
            move = self.state.rng.choices(names, weights=wts)[0]
            if move == "shot":
                self._speak(
                    self.narrator.say("rival_long_shot", riv=carrier.name, rival=rival)
                )
                self.set_pieces.shot(1, 2, mult=1.06, shooter=carrier)
            elif move == "cross":
                self.state.possession = 1
                if self.state.lane == 0:
                    self.state.lane = self.state.rng.choice((-1, 1))
                side_name = "izquierda" if self.state.lane < 0 else "derecha"
                winger = self.state.flank_player(1, side_name) or carrier
                self._speak(f"{winger.name} desborda {self.state.lane_text()} y busca el centro.")
                self.set_pieces.cross(1, crosser=winger)
            elif move == "dribble":
                self._rival_dribble(carrier)
            elif move == "through":
                self._rival_through_ball(carrier)
            else:
                partner = self.state.pick_receiver(1, "filtrado", exclude=carrier)
                self.state.zone = 3
                self.state.lane = 0
                self.state.ball_carrier = partner
                self.state.record_pass(1, carrier)
                self._sfx("balon", self.state.stereo_pan())
                self._speak(
                    self.narrator.say(
                        "rival_one_two", pas=carrier.name, rec=partner.name, rival=rival
                    )
                )
                self.set_pieces.shot(1, 3, shooter=partner)
            return

        # Zones 0-1: advance purposefully, switch wings, or attempt direct through ball
        if rz == 1 and self.state.roll(0.18 + urgency * 0.35):
            self._rival_through_ball(carrier)
            return

        if rz == 1 and self.state.roll(0.22):
            target_lane = -self.state.lane if self.state.lane != 0 else self.state.rng.choice((-1, 1))
            rec = self.state.pick_receiver(1, "corto", exclude=carrier)
            self.state.lane = target_lane
            self.state.zone = min(3, rz + step)
            self.state.ball_carrier = rec
            self._sfx("balon", target_lane * 0.85)
            self._speak(
                self.narrator.say(
                    "rival_switch_play",
                    pas=carrier.name,
                    rec=rec.name,
                    rival=rival,
                    banda=LANE_SIDE_NAME[target_lane],
                )
            )
            return

        self.state.zone = min(3, rz + step)
        if self.state.roll(0.55):
            self.state.lane = self.state.rng.choice((-1, 0, 1))
        next_c = self.state.pick_receiver(1, "corto", exclude=carrier)
        self.state.ball_carrier = next_c
        self.state.record_pass(1, carrier)
        self._sfx("balon", self.state.stereo_pan())
        self._speak(
            f"{rival} progresa con {next_c.name}, ahora {self.state.place_rival()}, "
            f"{self.state.lane_text()}."
        )

    def _recover_ball(
        self,
        text: str,
        zone: int,
        player: Player | None = None,
        space_bonus: float = 0.0,
    ) -> None:
        recoverer = player or self.state.pick_player(
            0, {"DEF": 3.0, "MED": 3.0, "DEL": 0.8, "POR": 0.0}
        )
        self.state.interceptions[0] += 1
        self.state.note(recoverer, 1)
        self.state.set_possession(0, zone, lane=self.state.lane, carrier=recoverer)
        if space_bonus > 0:
            self.state.space_bonus = max(self.state.space_bonus, space_bonus)
        if self._rival_aggression() > 0:
            self.state.space_bonus = max(self.state.space_bonus, 0.10)
        self.state.shift_momentum(1.0)
        self._sfx("balon", self.state.stereo_pan())
        if recoverer.name in text:
            self._speak(text)
        else:
            self._speak(f"{text} Lo recupera {recoverer.name}.")
        if self.state.roll(0.35):
            self._crowd_react("ovacion", 1.2)

    def _defend_in_block(self, rz: int, base: float, carrier: Player) -> None:
        """Dynamic 6-outcome block defense with stacking solidity, push-backs, and interceptions."""
        defender = self.state.pick_player(
            0, {"DEF": 4.2, "MED": 3.6, "DEL": 0.4, "POR": 0.0}
        )
        rival = self.state.team_name(1)
        tp = self.state.tactic_profile()
        dfn_edge = (self.state.rating(0, "dfn") - self.state.rating(1, "att")) / 100.0
        dfn_edge += play_edge(self.state, 0) * 0.6 + self.state.pitch.ball_edge * 0.8
        duel = self.state.duel_advantage(defender, carrier)
        solidity_bonus = self.state.block_solidity * BLOCK_SOLIDITY_STEP
        strength = base + dfn_edge * 0.55 + duel * 0.45 + tp["block_bonus"] + solidity_bonus
        reach = block_reach(rz)

        roll = self.state.rng.random()

        # 1) Clean interception between the lines
        if roll < max(0.14, min(0.55, strength)) * reach:
            target_z = block_recovery_zone(rz)
            bonus = 0.08 if self.state.block_solidity >= 2 else 0.0
            msg = self.narrator.say(
                "block_intercept", def_=defender.name, riv=carrier.name
            )
            self._recover_ball(msg, target_z, player=defender, space_bonus=bonus)
            return

        # 2) Push rival backwards (real spatial rollback!)
        if rz >= 1 and roll < strength * reach + BLOCK_PUSH_BACK:
            self.state.zone = max(0, rz - 1)
            self.state.block_solidity = min(3, self.state.block_solidity + 1)
            self.state.shift_momentum(0.7)
            self.state.fatigue[id(carrier)] = min(
                100.0, self.state.fatigue.get(id(carrier), 0.0) + 3.0
            )
            self._sfx("balon", self.state.stereo_pan())
            self._speak(
                self.narrator.say(
                    "block_push_back",
                    rival=rival,
                    riv=carrier.name,
                    def_=defender.name,
                    zona_r=self.state.place_rival(),
                )
            )
            return

        # 3) Trap rival against touchline -> win throw-in / turnover
        if roll < strength + BLOCK_PUSH_BACK + BLOCK_FORCE_WIDE:
            wing = self.state.lane if self.state.lane != 0 else self.state.rng.choice((-1, 1))
            self.state.lane = wing
            msg = self.narrator.say(
                "block_force_wide",
                riv=carrier.name,
                def_=defender.name,
                rival=rival,
                banda=LANE_SIDE_NAME[wing],
            )
            self._recover_ball(msg, 1, player=defender)
            self.subs.process_pending_substitution("el saque de banda")
            return

        # 4) Force a desperate long shot or forced cross when rival is impatient / in zone 2+
        if rz >= 2 and (self.state.rival_attack_turns >= 2 or roll < strength + 0.40):
            if self.state.lane != 0 and self.state.roll(0.35):
                self._speak(
                    f"Sin hueco por el centro, {carrier.name} busca el centro forzado {self.state.lane_text()}."
                )
                self.set_pieces.cross(1, mult=0.88, crosser=carrier)
                return
            self._speak(self.narrator.say("block_desperate_shot", riv=carrier.name))
            if self.state.roll(BLOCK_STOPS_SHOT + dfn_edge * 0.5):
                self.state.blocks[0] += 1
                self.state.shots[1] += 1
                self.state.shots_blocked[1] += 1
                self._sfx("barrera", self.state.stereo_pan())
                msg = self.narrator.say(
                    "block_shot_blocked", def_=defender.name, riv=carrier.name
                )
                self._recover_ball(msg, 1, player=defender, space_bonus=0.08)
            else:
                self.set_pieces.shot(1, 2, mult=0.95, shooter=carrier)
            return

        # 5) Hold the line and stack solidity (only on first turn in zone, never loops endlessly)
        if self.state.rival_attack_turns < 2 and roll < strength + 0.52:
            self.state.block_solidity = min(3, self.state.block_solidity + 1)
            self.state.shift_momentum(0.35)
            self._speak(
                self.narrator.say(
                    "block_hold_solid",
                    rival=rival,
                    riv=carrier.name,
                    def_=defender.name,
                )
            )
            return

        # 6) Rival creativity breaks through the block
        self.state.block_solidity = max(0, self.state.block_solidity - 1)
        self._speak(
            self.narrator.say("block_broken", riv=carrier.name, rival=rival)
        )
        self._rival_advance(1)

    def _offside_trap(self, carrier: Player) -> None:
        """High-risk/high-reward offside trap when rival builds in open field."""
        leader = self.state.pick_player(0, {"DEF": 6.0, "MED": 1.0, "DEL": 0.0, "POR": 0.0})
        dfn_edge = (self.state.rating(0, "dfn") - self.state.rating(1, "att")) / 100.0
        success_prob = 0.52 + dfn_edge * 0.65 + self.state.block_solidity * 0.04
        if self.state.roll(success_prob):
            self._sfx("silbato")
            self.state.shift_momentum(1.2)
            self._speak(
                self.narrator.say(
                    "offside_trap_win",
                    riv=carrier.name,
                    def_=leader.name,
                    rival=self.state.team_name(1),
                )
            )
            self.state.set_possession(0, 1, carrier=leader)
            self.subs.process_pending_substitution("el fuera de juego")
        else:
            striker = self.state.pick_scorer(1, header=False)
            self._speak(self.narrator.say("offside_trap_fail", riv=striker.name))
            self.state.zone = 3
            self.state.lane = 0
            self.set_pieces.shot(1, 3, mult=1.22, shooter=striker)

    def _defense_turn(self) -> None:
        rz = self.state.zone
        if rz >= 2:
            self.state.rival_attack_turns += 1
        else:
            self.state.rival_attack_turns = 0
        carrier = self.state.ensure_ball_carrier(1)
        rival = self.state.team_name(1)
        sol_txt = (
            f" Bloque firme, nivel {self.state.block_solidity}."
            if self.state.block_solidity > 0
            else ""
        )
        self._speak(
            f"Minuto {self.state.minute_text()}. {rival} tiene el balón "
            f"{self.state.place_rival()}, {self.state.lane_text()}. Lo lleva {carrier.name}.{sol_txt}"
        )
        self._crowd_boo_rival(rz)
        if rz >= 3 and not self.state.auto:
            self._speak("Cuidado: una falta ahora sería penal.")
        if rz >= 2 and self.state.lane != 0:
            side_name = "izquierda" if self.state.lane < 0 else "derecha"
            self.state.flank_attacks[side_name] += 1
            self.state.last_flank = (side_name, self.state.turn)
            guard = self.state.flank_defender(side_name)
            if guard is not None and not self.state.auto:
                self._speak(f"Por tu banda {side_name} defiende {guard.name}.")

        d_keys: list[str] = []
        options: list[str] = []
        weights: list[int] = []
        quick_keys: dict[str, int] = {}

        def add_def(key: str, label: str, weight: int, quick: str) -> None:
            quick_keys[quick] = len(d_keys)
            d_keys.append(key)
            options.append(label)
            weights.append(weight)

        add_def("presionar", "Presionar arriba", 26, "1")
        add_def("bloque", "Defender en bloque", 34, "2")
        add_def("marcar", "Salir a marcar", 15, "3")
        add_def("contra", "Preparar contraataque", 17, "4")
        if rz >= 1:
            add_def("barrida", "Barrida", 5, "5")
        if rz in (1, 2):
            add_def("falta_tactica", "Falta táctica", 1, "6")
            add_def("fuera_juego", "Trampa del fuera de juego", 5, "7")

        choice = self._choose("¿Cómo defiendes?", options, weights, quick_keys)
        if self.state.abandoned:
            return
        d_action = d_keys[choice]
        if self.state.roll(0.004 / self.state.factor):
            self.set_pieces.foul(1, 3 - rz, "mano")
            return

        # Prevent endless passive turns when rival is already near/in your box!
        if (
            self.state.factor > 1
            and rz <= 1
            and d_action in ("presionar", "marcar", "contra")
            and not self.state.roll(1.30 / self.state.factor)
        ):
            defender = self.state.pick_player(0, {"DEF": 3.5, "MED": 3.5, "DEL": 0.4, "POR": 0.0})
            key_map = {
                "presionar": "quiet_defense_press",
                "marcar": "quiet_defense_mark",
                "contra": "quiet_defense_counter",
            }
            self._speak(
                self.narrator.say(
                    key_map[d_action], def_=defender.name, riv=carrier.name, rival=rival
                )
            )
            return

        base = 0.25 + (self.state.rating(0, "mid") - self.state.rating(1, "mid")) / 100.0 * 0.6
        behind_risk = float(self.state.tactic_profile().get("behind_risk", 0.0))

        if d_action == "presionar":
            defender = self.state.pick_player(0, {"DEL": 2.5, "MED": 4.0, "DEF": 2.0, "POR": 0.0})
            # High press burns a touch of extra stamina
            self.state.fatigue[id(defender)] = min(
                100.0, self.state.fatigue.get(id(defender), 0.0) + 2.0
            )
            if self.state.roll(base + 0.13 + self.state.duel_advantage(defender, carrier) * 0.45):
                msg = self.narrator.say("press_win", def_=defender.name, riv=carrier.name, rival=rival)
                self._recover_ball(msg, 3 - rz, player=defender, space_bonus=0.07)
            else:
                self._speak(self.narrator.say("press_fail", riv=carrier.name, rival=rival))
                self._rival_advance(2 if self.state.roll(0.38 + behind_risk) else 1)
        elif d_action == "bloque":
            self._defend_in_block(rz, base, carrier)
        elif d_action == "marcar":
            defender = self.state.pick_player(0, {"DEF": 4.0, "MED": 3.0, "DEL": 0.3, "POR": 0.0})
            duel = self.state.duel_advantage(defender, carrier)
            self._speak(f"Sales a marcar: {defender.name} va a por {carrier.name}.")
            if self.state.roll(base + 0.09 + duel * 0.65):
                msg = self.narrator.say("mark_win", def_=defender.name, riv=carrier.name)
                self._recover_ball(msg, 3 - rz, player=defender)
            elif self.state.roll(0.07 * self.state.weather.slide_foul_mod):
                self._speak(f"{defender.name} llega tarde al marcaje.")
                self.set_pieces.foul(0, rz, "normal")
            elif self.state.roll(0.42 - duel * 0.4):
                self._speak(f"{carrier.name} se quita la marca de {defender.name}.")
                self._rival_advance(1)
            else:
                self._speak(
                    self.narrator.say("mark_stall", def_=defender.name, riv=carrier.name)
                )
        elif d_action == "contra":
            defender = self.state.pick_player(0, {"DEF": 3.5, "MED": 3.5, "DEL": 0.5, "POR": 0.0})
            bonus_def = 0.06 if self.state.tactic in ("defensivo", "muy_defensivo") else 0.0
            if self.state.roll(base - 0.02 + bonus_def + self._rival_aggression() * 0.4):
                msg = self.narrator.say("counter_win", def_=defender.name, rival=rival)
                self._recover_ball(msg, 2, player=defender, space_bonus=0.16)
            else:
                self._rival_advance(1)
        elif d_action == "barrida":
            self._sfx("barrida", self.state.stereo_pan())
            defender = self.state.pick_player(0, {"DEF": 4.5, "MED": 2.5, "DEL": 0.3, "POR": 0.0})
            duel = self.state.duel_advantage(defender, carrier)
            clean_prob = (
                0.42
                + (self.state.rating(0, "dfn") - self.state.rating(1, "att")) / 100.0 * 0.65
                + duel * 0.5
            ) / self.state.weather.slide_foul_mod
            if self.state.roll(clean_prob):
                self._recover_ball(
                    f"¡Barrida limpia de {defender.name}! Roba el balón a {carrier.name}.",
                    3 - rz,
                    player=defender,
                )
            elif self.state.roll(0.68 * self.state.weather.slide_foul_mod):
                self.set_pieces.foul(0, rz, "barrida")
            else:
                self._speak(f"{carrier.name} salta la barrida de {defender.name} y pasa de largo.")
                self._rival_advance(2)
        elif d_action == "falta_tactica":
            if self.state.roll(0.92):
                self.set_pieces.foul(0, rz, "tactica")
            else:
                request_phrase(self.io, self.state.muted, "arbitro_no_ve")
                self._speak("El árbitro deja seguir.")
                self._rival_advance(1)
        else:
            self._offside_trap(carrier)

    # ------------------------------------------------------- Match Flow & Dynamic Events
    def _ambient_foul(self) -> None:
        aggr = self.state.aggression_level()
        # A foul only happens against the player who has the ball: the side without it offends.
        carrier_team = self.state.possession
        offender = 1 - carrier_team
        victim = self.state.ensure_ball_carrier(carrier_team)
        # Zones already follow the side in possession, including the visitors.
        zr, edge = self._foul_spot(self.state.zone)
        self._speak(f"Minuto {self.state.minute_text()}.")
        if self.state.roll(0.05):
            f_type = "mano"
        elif aggr >= 0.45 and self.state.roll(0.28):
            f_type = "barrida"
        elif aggr >= 0.35 and zr == 2 and self.state.roll(0.22):
            f_type = "tactica"
        else:
            f_type = "normal"
        self.set_pieces.foul(offender, zr, f_type, victim=victim, edge=edge)

    def _midfield_clash(self) -> None:
        p0 = self.state.pick_player(0, {"MED": 4.0, "DEF": 2.5, "DEL": 1.5, "POR": 0.0})
        p1 = self.state.pick_player(1, {"MED": 4.0, "DEF": 2.5, "DEL": 1.5, "POR": 0.0})
        self._sfx("choque", self.state.stereo_pan())
        self.state.add_tension(3.0)
        aggr = self.state.aggression_level()
        # If match is already heated, a midfield clash can boil over into a hard foul
        if aggr >= 0.50 and self.state.roll(0.25 + aggr * 0.20):
            offender = 1 - self.state.possession
            self._speak(f"Minuto {self.state.minute_text()}.")
            zone, edge = self._foul_spot(self.state.zone)
            self.set_pieces.foul(
                offender, zone, "barrida" if self.state.roll(0.45) else "normal",
                victim=self.state.ensure_ball_carrier(self.state.possession), edge=edge,
            )
            return
        winner_idx = 0 if self.state.roll(0.50 + self.state.duel_advantage(p0, p1)) else 1
        winner_player = p0 if winner_idx == 0 else p1
        tpl = "heated_clash" if aggr >= 0.35 else "midfield_clash"
        self._speak(
            self.narrator.say(
                tpl,
                jug=p0.name,
                riv=p1.name,
                ganador=self.state.team_name(winner_idx),
            )
        )
        zone = self.state.zone if winner_idx == self.state.possession else 3 - self.state.zone
        self.state.set_possession(winner_idx, zone, lane=0, carrier=winner_player)

    def _unexpected_pitch_incident(self) -> None:
        """Emergent unscripted pitch moment (slip under pressure or sudden space opening)."""
        att_idx = self.state.possession
        def_idx = 1 - att_idx
        att = self.state.ensure_ball_carrier(att_idx)
        defender = self.state.pick_player(def_idx, {"DEF": 4.5, "MED": 2.5, "DEL": 0.2, "POR": 0.0})
        self._sfx("balon", self.state.stereo_pan())
        self._speak(
            f"Minuto {self.state.minute_text()}. "
            + self.narrator.say("unexpected_slip", def_=defender.name, att=att.name)
        )
        self.state.zone = min(3, max(2, self.state.zone + 1))
        if att_idx == 0:
            self.state.space_bonus = max(self.state.space_bonus, 0.14)
            self._attack_turn()
        else:
            self._defense_turn()

    def _announce_moods(self) -> None:
        """Say aloud when a side turns desperate, frustrated or confident."""
        for line in self.mood_announcer.lines(self.state):
            self._speak(line)
            if "desespera" in line:
                self.state.add_highlight(line)

    def _warn_tired_on_bad_pitch(self) -> None:
        """On a risky pitch, call out your most tired player every so often."""
        st = self.state
        pitch = st.pitch
        if st.auto or st.muted or not pitch.is_risky:
            return
        every = (12 if pitch.key == "malo" else 20) * st.factor
        if st.turn <= 0 or st.turn % every != 0:
            return
        tired = [
            (st.fatigue.get(id(p), 0.0), p)
            for p in st.xi[0]
            if id(p) not in st.injured and st.fatigue.get(id(p), 0.0) >= TIRED_ON_BAD_PITCH
        ]
        if tired:
            self._speak(tired_player_warning(pitch, max(tired, key=lambda item: item[0])[1].name))

    def _check_late_match_tension(self) -> None:
        if (
            self.state.final_stretch_announced
            or self.state.muted
            or self.state.minute() < 80
        ):
            return
        if abs(self.state.goals[0] - self.state.goals[1]) <= 1:
            self.state.final_stretch_announced = True
            self._crowd_react("ovacion", 1.4)
            self._speak(self.narrator.say("late_tension"))

    def _play_turn(self) -> None:
        self._check_late_match_tension()
        self.commentary.late_match()
        self._update_rival_context_and_tension()
        self._announce_moods()
        self._warn_tired_on_bad_pitch()
        self.subs.check_injuries()
        self.subs.ai_waste_time()
        self.subs.ai_substitutions(1)
        self.subs.ai_substitutions(0)
        self.tactics.ai_adjust(1)
        self.tactics.ai_adjust(0)
        self.booth.after_changes()
        if self.state.workload is not None:
            self.state.record_workload_turn()
        self.state.refresh_ratings()
        self.state.possession_turns[self.state.possession] += 1
        self.state.drought_turns[self.state.possession] += 1

        aggr = self.state.aggression_level()
        rush = max(self.state.desperation(0), self.state.desperation(1))
        foul_cut = (0.06 + aggr * 0.04 + rush * 0.03) / self.state.factor
        throw_cut = foul_cut + 0.09 / self.state.factor
        clash_cut = throw_cut + (0.04 + aggr * 0.035) / self.state.factor
        slip_cut = clash_cut + (
            0.014 * self.state.weather.slide_foul_mod * self.state.pitch.slip_mod
        ) / self.state.factor

        roll = self.state.rng.random()
        if roll < foul_cut:
            self._ambient_foul()
        elif roll < throw_cut:
            self.set_pieces.throw_in()
        elif roll < clash_cut:
            self._midfield_clash()
        elif roll < slip_cut:
            self._unexpected_pitch_incident()
        else:
            self.state.drift_depth()
            if self.state.possession == 0:
                self._attack_turn()
            else:
                self._defense_turn()

        self.state.turn += 1
        self.state.decay_momentum()
        self.subs.apply_turn_fatigue()

    def _captain_names(self) -> tuple[str | None, str | None]:
        """Armband wearers of the two starting elevens (user first)."""
        names: list[str | None] = []
        for idx in (0, 1):
            cap = pick_captain(self.state.xi[idx])
            names.append(cap.name if cap else None)
        return names[0], names[1]

    def _added_time(self, base: int = 45) -> int:
        """Raise the board at `base` (45 or 90) and play the added minutes for real."""
        if self.state.suspended_match:
            return 0
        # Normal stoppages make up at most NORMAL_ADDED_MINUTES; real idle time is made up on top.
        idle = min(self.state.idle_seconds, self.state.lost_seconds)
        normal = int(round((self.state.lost_seconds - idle) / 60.0))
        mins = max(
            1,
            min(MAX_ADDED_MINUTES, min(NORMAL_ADDED_MINUTES, normal) + int(round(idle / 60.0))),
        )
        self.state.lost_seconds = 0.0
        extra_turns = max(1, int(round(mins * 60.0 / self.state.turn_seconds)))
        notes = ""
        if self.state.wasted_seconds >= 30:
            notes += " Se repone también el tiempo que se perdió a propósito."
        if self.state.idle_seconds >= 60:
            notes += " Se repone también el tiempo que el partido estuvo detenido sin pausar."
        self.state.wasted_seconds = 0.0
        self.state.idle_seconds = 0.0
        plural = "" if mins == 1 else "s"
        self._sfx("cambio")
        self._speak(
            f"El cuarto árbitro levanta el tablero: {mins} minuto{plural} de tiempo añadido.{notes}"
        )
        self.state.added_base = base
        played = 0
        try:
            for _ in range(extra_turns):
                if self.state.abandoned or self.state.suspended_match:
                    break
                self._play_turn()
                played += 1
        finally:
            self.state.added_base = None
            # The clock restarts from 45:00 / 90:00 once the added minutes are played.
            self.state.clock_offset_turns += played
        return extra_turns

    def _halftime_menu(
        self, next_half: str, summary: tuple[str, list[str]] | None = None
    ) -> None:
        while True:
            options = [
                "Sí, modificar mi alineación",
                f"No, comenzar el {next_half}",
                "Leer mi alineación en el campo",
                "Táctica: esquema, posiciones, cobradores, roles y mentalidad",
            ]
            if summary:
                options.append("Repetir el resumen")
            choice = self.io.choose(
                f"Descanso. {self.subs.remaining_subs_text(0)}. "
                f"¿Quieres modificar tu alineación antes del {next_half}?",
                options,
                shortcuts=self.build_shortcuts(),
            )
            if choice is None:
                continue
            if choice == 1:
                return
            if choice == 0:
                self.subs.open_substitution_menu()
            elif choice == 2:
                self.subs.read_lineup()
            elif choice == 3:
                self.tactics.in_match_menu()
            elif choice == 4 and summary:
                self.io.read_summary_stream(summary[0], summary[1])

    def _halftime(self, ended_half: str, next_half: str) -> None:
        for pid in self.state.fatigue:
            self.state.fatigue[pid] = max(0.0, self.state.fatigue[pid] - 15.0)
        self.state.tension *= 0.65
        self.state.update_moods()
        self._sfx("silbato_descanso")
        self._speak(f"Final del {ended_half}.")
        self._speak(self.state.scoreboard_text())
        summary: tuple[str, list[str]] | None = None
        if ended_half == "primer tiempo":
            self.commentary.halftime()
            self.state.halftime_snapshot = self.state.snapshot()
            half_lines = self.state.summary_lines(
                "Resumen del primer tiempo", self.state.halftime_snapshot
            )
            half_lines.append(
                match_mvp_line(compute_player_values(self.state), live=True).replace(
                    "hasta ahora", "en el primer tiempo"
                )
            )
            if self.state.pitch.warning:
                half_lines.append(self.state.pitch.warning)
            summary = ("Resumen del primer tiempo", half_lines)
        if not self.state.auto:
            self.io.play_menu_music()
            if summary:
                self.io.read_summary_stream(summary[0], summary[1])
                if self._home_team_trails_by(2):
                    request_phrase(self.io, self.state.muted, "local_pierde")
                self.booth.halftime_analysis()
            prev_in_play = self.state.ball_in_play
            self.state.ball_in_play = False
            try:
                if self.state.pending_substitution:
                    self.state.pending_substitution = False
                    self.io.update_hud(self.state.hud_status())
                    self.io.speak(
                        "Habías pedido un cambio al cuarto árbitro. Puedes hacerlo ahora en el descanso."
                    )
                    self.subs.open_substitution_menu()
                self.subs.apply_planned()
                self._halftime_menu(next_half, summary)
            finally:
                self.state.ball_in_play = prev_in_play
            self.io.stop_music(800)
            self.booth.after_changes(force=True)
        self._sfx("silbato")
        self._speak(f"Comienza el {next_half}.")
        if ended_half == "primer tiempo":
            self.booth.second_half()

    def _home_team_trails_by(self, margin: int) -> bool:
        """True when a known home team is losing by `margin` goals or more."""
        ctx = self.commentary.context
        if ctx is None or ctx.home_index is None:
            return False
        home = ctx.home_index
        return self.state.goals[1 - home] - self.state.goals[home] >= margin

    def _announce_aggregate(self) -> None:
        agg = self.state.aggregate()
        if self.state.penalties:
            winner = self.state.team_name(
                0 if self.state.penalties[0] > self.state.penalties[1] else 1
            )
            self._speak(
                f"Global {agg[0]} a {agg[1]}. Pasa {winner} en los penales."
            )
            return
        winner_idx = self.state.decided_winner()
        if winner_idx is None:
            return
        if agg[0] == agg[1] and self.state.table_advantage is not None:
            self._speak(
                f"Global empatado {agg[0]} a {agg[1]}. Pasa "
                f"{self.state.team_name(winner_idx)} por estar mejor ubicado en la tabla."
            )
        elif agg[0] == agg[1]:
            self._speak(
                f"Global empatado {agg[0]} a {agg[1]}. Pasa "
                f"{self.state.team_name(winner_idx)} por tener más goles de visitante."
            )
        else:
            self._speak(
                f"Global {self.state.team_name(0)} {agg[0]}, "
                f"{self.state.team_name(1)} {agg[1]}. Pasa {self.state.team_name(winner_idx)}."
            )

    def _cleanup(self) -> None:
        self.io.stop_crowd()
        for team_idx in (0, 1):
            for player in self.state.teams[team_idx].players:
                if (
                    player.suspended_matches > 0
                    and id(player) in self.state.excluded_suspended[team_idx]
                ):
                    player.suspended_matches -= 1

    def play(self) -> MatchResult:
        """Run the match from kickoff to final whistle and return MatchResult."""
        self.io.update_hud(self.state.hud_status())
        if not self.state.muted:
            self.io.play_theme("musica_versus", volume=0.7)
        self._speak(
            f"{self.state.title}. {self.state.team_name(0)} contra {self.state.team_name(1)}. "
            "Pulsa F1 para ver los atajos. Con X abres la táctica y con C pides un cambio al cuarto árbitro."
        )
        self.booth.greeting()
        if not self.state.muted:
            self._speak(
                f"Tu equipo sale con {self.state.scheme_label(0)}. "
                f"{self.state.team_name(1)} juega con {self.state.scheme_label(1)}."
            )
        if self.state.stadium:
            self._speak(f"Hoy se juega en {self.state.stadium}.")
        self._speak(self.state.weather.announcement)
        self._speak(self.state.pitch.announcement)
        if self.state.pitch.warning:
            self._speak(self.state.pitch.warning)
        self._speak(self.state.referee.announcement())
        if self.state.attendance:
            self._speak(self.state.attendance[0])
        self.commentary.introduction()
        if self.state.first_leg is not None:
            home_msg = (
                "Hoy juegas de local"
                if self.state.home_index == 0
                else "Hoy juegas de visitante"
            )
            self._speak(
                f"Partido de vuelta. En la ida, {self.state.team_name(0)} "
                f"{self.state.first_leg[0]}, {self.state.team_name(1)} "
                f"{self.state.first_leg[1]}. {home_msg}."
            )
            if self.state.table_advantage is not None:
                self._speak(
                    f"Si el global queda empatado, pasa "
                    f"{self.state.team_name(self.state.table_advantage)} "
                    "por estar mejor ubicado en la tabla, sin tiempo extra."
                )

        if not self.state.muted:
            self.io.pause(4500)
            self.io.stop_music(1200)
            factor = self.state.attendance[1] if self.state.attendance else 1.0
            self.io.start_crowd(factor)

        if not self.state.auto and self.prematch_menu:
            prev_in_play = self.state.ball_in_play
            self.state.ball_in_play = False
            try:
                self.tactics.prematch_menu()
            finally:
                self.state.ball_in_play = prev_in_play
            self.state.refresh_ratings()

        # Drawn here (before the walkout) so the toss narration can match it; the draw
        # itself and the RNG sequence are unchanged.
        first_possession = self.state.rng.choice((0, 1))
        if (
            self.state.settings.ceremonies_enabled
            and not self.state.auto
            and not self.state.muted
        ):
            play_beats(
                self.io,
                prematch_beats(
                    user_name=self.state.team_name(0),
                    rival_name=self.state.team_name(1),
                    kickoff_team=first_possession,
                    home_index=self.state.home_index,
                    is_final=is_final_phase(self.state.title),
                    captains=self._captain_names(),
                ),
            )

        self.booth.pregame()
        self._sfx("silbato")
        self.commentary.kickoff()
        self.state.set_possession(first_possession, 1, lane=0, depth=KICKOFF)

        try:
            while (
                self.state.turn < self.state.total_turns
                and not self.state.abandoned
                and not self.state.suspended_match
            ):
                if self.state.turn == self.state.halftime_turn:
                    self.state.halftime_turn = -1
                    self.state.total_turns += self._added_time()
                    if self.state.abandoned or self.state.suspended_match:
                        break
                    self._halftime("primer tiempo", "segundo tiempo")
                self._play_turn()

            if not self.state.abandoned:
                self._added_time(90)

            if (
                not self.state.abandoned
                and not self.state.suspended_match
                and self.state.knockout
                and self.state.decided_winner() is None
            ):
                skip_et = self.state.no_extra_time and self.state.first_leg is not None
                if skip_et:
                    self._speak(
                        "El global sigue igualado. En esta competición no hay tiempo extra: "
                        "se define en los penales."
                    )
                elif self.state.first_leg is not None:
                    msg = (
                        "El global sigue igualado, también en goles de visitante. Habrá tiempo extra."
                        if self.state.away_goals_rule
                        else "El global sigue igualado. Habrá tiempo extra."
                    )
                    self._speak(msg)
                else:
                    self._speak(
                        "Empate al final del tiempo reglamentario. Habrá tiempo extra."
                    )
                self.state.add_highlight(
                    "Se va directo a los penales." if skip_et else "Se va al tiempo extra."
                )
                if not skip_et:
                    self.state.grant_extra_time_substitution()
                    if self.state.max_substitutions is not None:
                        self._speak(
                            f"Por el tiempo extra, cada equipo recibe un cambio adicional. "
                            f"{self.subs.remaining_subs_text(0)}."
                        )
                    self.subs.process_pending_substitution("el inicio del tiempo extra")
                self._sfx("silbato")
                base_turn = self.state.turn
                self.state.total_turns = base_turn + (0 if skip_et else 15 * self.state.factor)
                self.state.halftime_turn = base_turn + 7 * self.state.factor
                while (
                    self.state.turn < self.state.total_turns
                    and not self.state.abandoned
                    and not self.state.suspended_match
                ):
                    if self.state.turn == self.state.halftime_turn:
                        self.state.halftime_turn = -1
                        self._halftime(
                            "primera parte del tiempo extra",
                            "segunda parte del tiempo extra",
                        )
                    self._play_turn()
                if not self.state.abandoned and self.state.decided_winner() is None:
                    self.set_pieces.penalty_shootout()
                    assert self.state.penalties is not None
                    self.state.add_highlight(
                        f"Se decide en los penales: {self.state.team_name(0)} "
                        f"{self.state.penalties[0]}, {self.state.team_name(1)} "
                        f"{self.state.penalties[1]}."
                    )

            self._sfx("silbato_final")
            if not self.state.abandoned:
                self.subs.record_unexecuted_plan()
                self._speak("¡Final del partido!")
                self._speak(self.state.scoreboard_text())
                if self.state.penalties:
                    self._speak(
                        f"Penales: {self.state.team_name(0)} {self.state.penalties[0]}, "
                        f"{self.state.team_name(1)} {self.state.penalties[1]}."
                    )
                if self.state.first_leg is not None:
                    self._announce_aggregate()
                self.commentary.full_time()
                self._speak(match_mvp_line(compute_player_values(self.state)))
                if self.state.goals == [0, 0] and not self.state.penalties:
                    request_phrase(self.io, self.state.muted, "empate_cero")
                self.booth.full_time()
        finally:
            self._cleanup()

        if not self.state.muted and not self.state.abandoned:
            g0, g1 = self.state.goals
            if self.state.penalties:
                winner = 0 if self.state.penalties[0] > self.state.penalties[1] else 1
            elif self.state.first_leg is not None:
                winner = self.state.decided_winner()
            elif g0 != g1:
                winner = 0 if g0 > g1 else 1
            else:
                winner = None
            if winner == 0:
                self.io.play_jingle("musica_victoria", 6000)
            elif winner == 1:
                self.io.play_jingle("musica_derrota", 5000)

        return self.state.build_result()
