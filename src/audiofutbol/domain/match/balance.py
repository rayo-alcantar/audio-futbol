"""Tuning that keeps an interactive match even when both teams have the same quality.

The user decides every ball, so one safe option repeated each turn must not beat an equal rival.
The numbers here were measured with scripted players over hundreds of matches; see
`tests/test_match_balance.py` for the bands they have to stay in.
"""

from __future__ import annotations

# Base chance of a short pass by the zone it starts from. Entering the box is the hard one.
_SHORT_PASS = (0.80, 0.74, 0.58, 0.68)
_CARRY = (0.70, 0.64, 0.50, 0.60)
_THROUGH_BALL = (0.38, 0.32, 0.36, 0.36)
_LONG_PASS = (0.50, 0.38, 0.40, 0.40)
# How much of its strength a low block keeps while the rival still builds in its own half.
_BLOCK_REACH = (0.45, 0.60, 1.0, 1.0)
BLOCK_PUSH_BACK = 0.10
BLOCK_FORCE_WIDE = 0.05
BLOCK_SOLIDITY_STEP = 0.02
BLOCK_STOPS_SHOT = 0.35
# Share of the fouls suffered inside the box that really are penalties; the rest are at the edge.
BOX_FOUL_IS_PENALTY = 0.12


def short_pass_chance(zone: int) -> float:
    return _SHORT_PASS[max(0, min(3, zone))]


def carry_chance(zone: int) -> float:
    return _CARRY[max(0, min(3, zone))]


def through_ball_chance(zone: int) -> float:
    return _THROUGH_BALL[max(0, min(3, zone))]


def long_pass_chance(zone: int) -> float:
    return _LONG_PASS[max(0, min(3, zone))]


def block_reach(rival_zone: int) -> float:
    return _BLOCK_REACH[max(0, min(3, rival_zone))]


def block_recovery_zone(rival_zone: int) -> int:
    """A team waiting in a block wins the ball in its own half, never next to the rival goal."""
    return min(1, 3 - rival_zone)
