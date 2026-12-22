"""Team scoring. Every weight lives in WEIGHTS (documented below).

A team-building style (tab 2) is NOT a separate engine: it is a dict of weight overrides from
STYLE_WEIGHTS, merged over WEIGHTS and passed to the same make_profile / score_parts / build_team.
The style_* weights are all 0 in WEIGHTS, so "balance" scores exactly like Stage 1.

Individual strength (same for every style), from real data only:
    strength = clamp((BST - 300) / 300, 0, 1.3)            base stats of the form used (Mega forme if Mega)
             + sqrt(usage)                                  Smogon weighted usage share, gen9nationaldex
                                                            first, gen9ou when the species has no
                                                            nationaldex entry (data/processed/usage.json)
             + ability_rating * (min(rating, 3) - 3)        Showdown ability rating; only punishes bad
                                                            abilities (Truant, Slow Start, Defeatist ...)
    and the team gets WEIGHTS["strength"] * sum(strength).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import moves as mv
from .data_loader import GameData
from .sets import BULKY_SUM, PokemonSet, bulk
from .types import defensive_profile, effectiveness

WEIGHTS: dict[str, float] = {
    # Defense, per attacking type: penalty = shared_weakness * (weak - resists)^2 when >= 2 members are weak.
    "shared_weakness": 4.0,
    "quad_weak_factor": 1.5,   # a 4x weakness counts as 1.5 weak members
    "resist": 1.0,             # reward per resisting/immune member per attacking type ...
    "resist_cap": 2,           # ... counting at most this many members per type
    "immune": 1.0,             # extra reward per attacking type the team has an immunity to
    # Offense, per defending (single) type
    "coverage": 2.0,           # reward if some member hits it super-effectively
    "unhittable": 4.0,         # penalty if no member hits it at least neutrally
    # Individual strength: strength = clamp((BST-300)/300, 0, 1.3) + sqrt(usage share) + ability term
    "strength": 10.0,
    # Ability quality: strength += ability_rating * (min(rating, 3) - 3); punishes Truant / Slow Start / Defeatist
    "ability_rating": 0.2,
    # Required roles
    "no_speed_control": 25.0,  # no fast member (base Spe >= fast_speed), Choice Scarf, priority or speed-control move
    "fast_speed": 100,
    "no_pivot": 25.0,          # no bulky member at all
    "pivot_partial": 0.4,      # fraction of no_pivot applied when bulky members exist but none has a pivot move / Regenerator
    # Type stacking: per member beyond 2 sharing one type
    "type_stack": 8.0,
    # Speed control from slowing the foe (Thunder Wave, Icy Wind, Trick Room, Sticky Web, Tailwind ...)
    # counts towards the speed-control requirement. Offense turns it off: it needs real speed.
    "slow_speed_counts": 1,
    # ---- style terms (tab 2). All 0 here, so the default / "balance" score is the Stage 1 score. ----
    # Per member:
    "style_attack": 0.0,        # x attacking base stat / 100 (stat of the categories the set attacks with)
    "style_speed": 0.0,         # x base Spe / 100
    "style_bulk": 0.0,          # x (HP + Def + SpD) / 300
    "style_priority": 0.0,      # has a priority attack
    "style_setup": 0.0,         # has a setup move (Swords Dance, Dragon Dance, Nasty Plot ...)
    "style_offense_item": 0.0,  # holds Choice Band / Specs / Scarf or Life Orb
    "style_recovery": 0.0,      # has a reliable recovery move (Recover, Roost, Slack Off ...)
    "style_no_recovery": 0.0,   # penalty when it has none (half for Regenerator)
    "style_status": 0.0,        # has a status move (Toxic, Will-O-Wisp, Thunder Wave ...)
    "style_regenerator": 0.0,   # has Regenerator
    "style_def_pivot": 0.0,     # bulky and has a pivot move or Regenerator
    "style_stall_item": 0.0,    # holds Leftovers / Heavy-Duty Boots / Black Sludge
    # Per team (once):
    "style_hazard": 0.0,        # some member sets hazards
    "style_hazard_removal": 0.0,  # some member removes hazards
}

OFFENSE_ITEMS = frozenset({"choiceband", "choicespecs", "choicescarf", "lifeorb"})
STALL_ITEMS = frozenset({"leftovers", "heavydutyboots", "blacksludge"})

STYLES = ("offense", "balance", "stall")
STYLE_WEIGHTS: dict[str, dict[str, float]] = {
    # Hit hard and fast: attacking stats, speed, priority, setup, coverage, offensive items.
    # Shared weaknesses / resists matter less.
    "offense": {
        "style_attack": 9.0, "style_speed": 6.0, "style_priority": 2.0, "style_setup": 3.0,
        "style_offense_item": 2.0, "coverage": 3.0, "unhittable": 5.0,
        "shared_weakness": 2.5, "resist": 0.6, "slow_speed_counts": 0,
    },
    # The Stage 1 weights, unchanged.
    "balance": {},
    # Wear the foe down: bulk, recovery, hazards + removal, status, Regenerator, defensive pivots,
    # Leftovers / Boots. Members without recovery are penalized. Raw strength matters a bit less.
    "stall": {
        "style_bulk": 12.0, "style_recovery": 5.0, "style_no_recovery": 6.0, "style_status": 2.0,
        "style_regenerator": 3.0, "style_def_pivot": 2.0, "style_stall_item": 2.0,
        "style_hazard": 6.0, "style_hazard_removal": 6.0,
        "shared_weakness": 5.0, "resist": 1.5, "strength": 7.0,
    },
}


def full_weights(weights: dict | None) -> dict:
    """WEIGHTS with any overrides applied (cheap when weights is already a full dict)."""
    if weights is None:
        return WEIGHTS
    return weights if len(weights) >= len(WEIGHTS) and weights.keys() >= WEIGHTS.keys() else {**WEIGHTS, **weights}


def style_weights(style: str) -> dict[str, float]:
    """Full weights dict for a style (WEIGHTS + overrides)."""
    return {**WEIGHTS, **STYLE_WEIGHTS[style]}


@dataclass
class Profile:
    key: tuple
    species: str
    types: tuple[str, ...]
    defense: tuple[float, ...]
    offense: tuple[float, ...]
    strength: float
    speed_control: bool
    bulky: bool
    pivot: bool
    is_mega: bool
    is_z: bool
    speed_reason: str | None
    set: PokemonSet
    attack: float = 0.0          # attacking base stat / 100 (categories the set really uses)
    recovery: bool = False
    hazard: bool = False
    hazard_removal: bool = False
    style_value: float = 0.0     # per-member style terms (0 with balance weights)


def attack_stat(data: GameData, s: PokemonSet) -> float:
    cats = {data.moves[m]["category"] for m in s.moves if mv.is_damaging(data.moves[m])}
    vals = [s.bs[1]] * ("Physical" in cats) + [s.bs[3]] * ("Special" in cats)
    return max(vals or [0]) / 100.0


def make_profile(data: GameData, s: PokemonSet, weights: dict | None = None) -> Profile:
    w = full_weights(weights)
    types = data.types
    dprof = defensive_profile(data, s.types, s.ability)
    dmg_types = {data.moves[m]["type"] for m in s.moves if mv.is_damaging(data.moves[m])}
    offense = tuple(max([effectiveness(data, a, [t]) for a in dmg_types] or [0.0]) for t in types)
    bst = sum(s.bs)
    usage = data.usage.get(s.species, {}).get("usage", 0.0)
    rating = data.abilities.get(s.ability, {}).get("rating", 3)
    # strength formula: see the module docstring
    strength = (min(max((bst - 300) / 300, 0.0), 1.3) + math.sqrt(max(usage, 0.0))
                + w["ability_rating"] * (min(rating, 3) - 3))
    slowing = any(mv.is_slowing(data.moves[m]) for m in s.moves)
    self_speed = any("speed_control" in mv.move_tags(data, m) and not mv.is_slowing(data.moves[m]) for m in s.moves)
    reason = None
    if s.bs[5] >= w["fast_speed"]:
        reason = "fast"
    elif s.item == "choicescarf":
        reason = "scarf"
    elif "priority" in s.tags:
        reason = "priority"
    elif self_speed:
        reason = "move"
    elif slowing and w["slow_speed_counts"]:
        reason = "slow"
    is_bulky = bulk(s.bs) >= BULKY_SUM
    regen = s.ability == "regenerator"
    has_pivot = is_bulky and ("pivot" in s.tags or regen)
    recovery = "recovery" in s.tags
    attack = attack_stat(data, s)
    sv = (w["style_attack"] * attack + w["style_speed"] * s.bs[5] / 100.0 + w["style_bulk"] * bulk(s.bs) / 300.0
          + w["style_priority"] * ("priority" in s.tags) + w["style_setup"] * ("setup" in s.tags)
          + w["style_offense_item"] * (s.item in OFFENSE_ITEMS)
          + w["style_recovery"] * recovery - w["style_no_recovery"] * (0.0 if recovery else 0.5 if regen else 1.0)
          + w["style_status"] * ("status" in s.tags) + w["style_regenerator"] * regen
          + w["style_def_pivot"] * has_pivot + w["style_stall_item"] * (s.item in STALL_ITEMS))
    return Profile(key=s.key(), species=s.species, types=tuple(s.types),
                   defense=tuple(dprof[t] for t in types), offense=offense, strength=strength,
                   speed_control=reason is not None, bulky=is_bulky, pivot=has_pivot,
                   is_mega=s.is_mega, is_z=s.is_z, speed_reason=reason, set=s, attack=attack,
                   recovery=recovery, hazard="hazard" in s.tags,
                   hazard_removal=any(mv.is_hazard_removal(m) for m in s.moves), style_value=sv)


def score_parts(team: list[Profile], ntypes: int, weights: dict | None = None) -> dict[str, float]:
    w = full_weights(weights)
    parts = {"defense": 0.0, "offense": 0.0, "strength": 0.0, "speed": 0.0, "pivot": 0.0, "stacking": 0.0,
             "style": 0.0}
    if not team:
        return parts
    d = 0.0
    qf, cap = w["quad_weak_factor"], w["resist_cap"]
    w_shared, w_resist, w_immune = w["shared_weakness"], w["resist"], w["immune"]
    # column i = every member's multiplier vs type i (same arithmetic order as a per-type loop)
    for col in zip(*(p.defense[:ntypes] for p in team)):
        weak = 0.0
        res = 0
        imm = 0
        for x in col:
            if x > 1:
                weak += qf if x > 2 else 1.0
            elif x < 1:
                res += 1
                if x == 0:
                    imm += 1
        if weak >= 2:
            net = weak - res
            if net > 0:
                d -= w_shared * net * net
        d += w_resist * min(res, cap) + (w_immune if imm else 0.0)
    parts["defense"] = d
    o = 0.0
    w_cov, w_unhit = w["coverage"], w["unhittable"]
    for col in zip(*(p.offense[:ntypes] for p in team)):
        best = max(col)
        if best >= 2:
            o += w_cov
        elif best < 1:
            o -= w_unhit
    parts["offense"] = o
    parts["strength"] = w["strength"] * sum(p.strength for p in team)
    if not any(p.speed_control for p in team):
        parts["speed"] = -w["no_speed_control"]
    if not any(p.pivot for p in team):
        parts["pivot"] = -w["no_pivot"] * (w["pivot_partial"] if any(p.bulky for p in team) else 1.0)
    counts: dict[str, int] = {}
    for p in team:
        for t in p.types:
            counts[t] = counts.get(t, 0) + 1
    parts["stacking"] = -w["type_stack"] * sum(c - 2 for c in counts.values() if c >= 3)
    parts["style"] = (sum(p.style_value for p in team) + w["style_hazard"] * any(p.hazard for p in team)
                      + w["style_hazard_removal"] * any(p.hazard_removal for p in team))
    return parts


def score_team(team: list[Profile], ntypes: int, weights: dict | None = None) -> float:
    return sum(score_parts(team, ntypes, weights).values())


def pivot_member(team: list[Profile], data: GameData) -> Profile | None:
    """The member acting as defensive pivot: bulky + pivot move/Regenerator, else best-resisting bulky member."""
    full = [p for p in team if p.pivot]
    pool = full or [p for p in team if p.bulky]
    if not pool:
        return None
    return min(pool, key=lambda p: (-sum(1 for x in p.defense if x < 1), -bulk(p.set.bs), p.species))


def team_summary(data: GameData, team: list[Profile]) -> dict:
    """Shared weaknesses, coverage gaps, speed control and pivot (the summary box and the explanation facts)."""
    types = data.types
    shared = []
    for i, t in enumerate(types):
        weak = sum(1 for p in team if p.defense[i] > 1)
        res = sum(1 for p in team if p.defense[i] < 1)
        if weak >= 2 and weak > res:
            shared.append((weak - res, weak, t, res))
    shared.sort(key=lambda x: (-x[0], -x[1], x[2]))
    uncovered = [t for i, t in enumerate(types) if max(p.offense[i] for p in team) < 2]
    unhittable = [t for i, t in enumerate(types) if max(p.offense[i] for p in team) < 1]
    speed = [p.set.name for p in team if p.speed_control]
    piv = pivot_member(team, data)
    return {"shared": shared[:4], "uncovered": uncovered, "unhittable": unhittable, "speed": speed,
            "pivot": piv.set.name if piv else None, "pivot_full": bool(piv and piv.pivot)}


def explain_member(data: GameData, team: list[Profile], idx: int, weights: dict | None = None) -> dict:
    """Score contribution of member idx and the concrete facts behind it (for the "why chosen" line)."""
    types = data.types
    n = len(types)
    me = team[idx]
    others = [p for j, p in enumerate(team) if j != idx]
    with_me = score_parts(team, n, weights)
    without = score_parts(others, n, weights)
    delta = {k: with_me[k] - without[k] for k in with_me}
    # types only this member hits super-effectively
    unique_cover = [types[i] for i in range(n)
                    if me.offense[i] >= 2 and all(p.offense[i] < 2 for p in others)]
    # team weaknesses (>=2 teammates weak) that this member resists
    covers_weak = [types[i] for i in range(n)
                   if me.defense[i] < 1 and sum(1 for p in others if p.defense[i] > 1) >= 2]
    only_speed = me.speed_control and not any(p.speed_control for p in others)
    piv = pivot_member(team, data)
    return {
        "total": sum(delta.values()), "parts": delta, "unique_cover": unique_cover,
        "covers_weak": covers_weak, "speed_control": me.speed_control, "only_speed": only_speed,
        "speed_reason": me.speed_reason, "is_pivot": piv is me, "strength": me.strength,
    }
