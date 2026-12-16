"""Opponent threat pool (tab 3): the damaging moves we assume an opponent Pokémon may carry.

The assumed set (engine/sets.build_set) holds only 4 moves, so a Garchomp set with Earthquake / Outrage
/ Swords Dance / Stealth Rock looks harmless to Fairy/Flying types, while real Garchomp often runs
Stone Edge or Fire Fang. The pool widens what the opponent can hit us with:

  1. the damaging moves of the assumed set (source "set"),
  2. every damaging move with >= THREAT_MIN_USAGE usage for the species in the Smogon usage stats
     (data/processed/usage.json: gen9nationaldex first, gen9ou otherwise), kept only if it is legal
     in the species' Cobblemon learnset under the current move-source setting (source "usage"),
  3. only when the species has no usage data: the best legal STAB move of each of its types
     (source "stab") and its best legal coverage move (source "coverage"), scored exactly like the
     set generator (engine/sets.move_value / coverage_value).

Moves the battle model never uses (situational, self-KO, charge / recharge: engine/moves.is_unusable)
are left out everywhere, so every pool move is one the 1v1 calculation really considers.
Order: set moves (set order), then usage moves (most used first, ties by id), then the fallbacks.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import moves as mv
from .data_loader import GameData
from .legality import Settings, legal_moves
from .sets import PokemonSet, coverage_value, move_value, se_types

THREAT_MIN_USAGE = 0.10


@dataclass(frozen=True)
class Threat:
    move: str
    usage: float | None      # usage share (0..1) when the species has usage data for this move
    source: str              # "set" | "usage" | "stab" | "coverage"


def battle_move(data: GameData, mid: str) -> bool:
    """A damaging move the 1v1 calculation uses (same filter as engine/matchup.battler)."""
    m = data.moves[mid]
    return mv.is_damaging(m) and not mv.is_unusable(mid, m) and "charge" not in m.get("flags", ())


def threat_pool(data: GameData, s: PokemonSet, settings: Settings) -> list[Threat]:
    usage_moves = data.usage.get(s.species, {}).get("moves", {})
    legal = legal_moves(data, s.species, settings)
    legal_set = set(legal)
    out: list[Threat] = []
    seen: set[str] = set()

    def add(mid: str, source: str) -> None:
        if mid not in seen:
            seen.add(mid)
            out.append(Threat(mid, usage_moves.get(mid), source))

    for mid in s.moves:
        if battle_move(data, mid):
            add(mid, "set")

    if usage_moves:
        common = sorted(((mid, pct) for mid, pct in usage_moves.items() if pct >= THREAT_MIN_USAGE),
                        key=lambda kv: (-kv[1], kv[0]))
        for mid, _pct in common:
            if mid in data.moves and mid in legal_set and battle_move(data, mid):
                add(mid, "usage")
        return out

    # no usage data: best STAB per type, then the best coverage move (generator scoring)
    pool = [m for m in legal if battle_move(data, m)]
    value = {m: move_value(data, m, s.types, s.bs, s.ability) for m in pool}
    for t in sorted(s.types):
        same = [m for m in pool if data.moves[m]["type"] == t and value[m] > 0]
        if same:
            add(min(same, key=lambda m: (-value[m], m)), "stab")
    have = [t.move for t in out]
    covered = se_types(data, have)
    used_types = {data.moves[m]["type"] for m in have}
    rest = [m for m in pool if m not in seen and value[m] > 0 and data.moves[m]["type"] not in s.types]
    if rest:
        add(min(rest, key=lambda m: (-coverage_value(data, m, value[m], covered, used_types), m)), "coverage")
    return out


def threat_moves(data: GameData, s: PokemonSet, settings: Settings) -> tuple[str, ...]:
    return tuple(t.move for t in threat_pool(data, s, settings))


__all__ = ["Threat", "threat_pool", "threat_moves", "THREAT_MIN_USAGE"]
