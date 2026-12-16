"""1v1 matchups (one of our candidates vs one opponent) and the tab 3 "beat this opponent" analysis.

A matchup, from the candidate's side:
  * Each side picks its damaging move that needs the fewest hits to KO the other (ties: higher
    priority, then more damage, then move id). Situational moves (Fake Out, Sucker Punch, Focus Punch
    ... engine/moves.py SITUATIONAL_MOVES) and self-KO moves are not used.
  * Turn order: higher move priority first, then higher battle Speed (engine/damage.speed: real Spe
    stat x 1.5 with Choice Scarf). A Speed tie counts as the candidate moving second (conservative).
  * win: the candidate KOs first (fewer hits, or the same number of hits and it moves first).
    A side without a damaging move can't win by damage.
  * Switch-in: the candidate first takes one hit of the opponent's best move (highest damage roll,
    as % of its HP), then the 1v1 starts from the HP that is left.
  * Label: "counter" = takes < COUNTER_MAX_PCT on the switch-in AND still wins after it,
           "check"   = wins the 1v1 from full HP but can't switch in safely,
           "bad"     = loses (בעייתי).
  * Score = win/lose + hits margin + switch-in damage + speed (weights in MATCHUP_WEIGHTS).
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from . import moves as mv
from .damage import (Fighter, avg_damage, causes_indirect_damage, damage_rolls, fighter, hits_to_ko, speed,
                     turns_for_hits, type_factor)
from .data_loader import GameData
from .search import TeamResult, build_team
from .legality import Settings
from .sets import PokemonSet, build_set

COUNTER_MAX_PCT = 35.0
MATCHUP_WEIGHTS = {
    "win": 10.0,          # +win / -win
    "margin": 3.0,        # per hit of difference in hits-to-KO ...
    "margin_cap": 3,      # ... capped at this many hits
    "switch": 8.0,        # x (0.5 - switch-in damage fraction): +4 at 0%, -4 at 100%
    "speed": 3.0,         # +moves first / -moves second
}
# tab 3 team objective (added to the balance team score)
TEAM_WEIGHTS = {
    "best_matchup": 1.0,      # x best matchup score any member has vs each opponent member
    "unbeaten": 40.0,         # penalty per opponent member no team member beats
    "opp_type_weak": 4.0,     # x (weak - resist)^2 per move type the opponent uses that >= 2 members are weak to
}
KEEP_PER_OPPONENT = 8         # best candidates per opponent member always kept in the search pool
LABEL_ORDER = {"counter": 0, "check": 1, "bad": 2}


@dataclass
class Plan:
    """One side's attack against the other."""
    move: str | None
    hits: float               # hits to KO from full HP (math.inf if it can't)
    first_avg: float          # average damage of the first hit (Multiscale applies)
    later_avg: float          # average damage of later hits
    max_first: int            # highest roll of the first hit
    priority: int
    eff: float                # type effectiveness incl. the defender's ability (0 = immune)
    residual: bool = False    # a status / hazard move that KOs a 1-HP defender (Shedinja)


@dataclass
class Matchup:
    cand: PokemonSet
    opp: PokemonSet
    mine: Plan
    theirs: Plan
    cand_speed: int
    opp_speed: int
    cand_hp: int
    opp_hp: int
    cand_first: bool
    win: bool
    win_after_switch: bool
    switch_pct: float         # highest-roll % of the candidate's HP taken on the switch-in
    hit_pct: float            # average % of the opponent's HP per hit of the candidate's move
    opp_hits_after_switch: float
    label: str
    score: float


@dataclass
class Battler:
    set: PokemonSet
    f: Fighter
    speed: int
    moves: tuple[str, ...]    # damaging moves it may use
    residual: tuple[str, ...] = ()   # moves that cause indirect damage (KO a 1-HP defender)


def battler(data: GameData, s: PokemonSet, level: int) -> Battler:
    f = fighter(data, s, level)
    usable = tuple(m for m in s.moves if mv.is_damaging(data.moves[m]) and not mv.is_unusable(m, data.moves[m])
                   and "charge" not in data.moves[m].get("flags", ()))
    residual = tuple(m for m in s.moves if causes_indirect_damage(data.moves[m]))
    return Battler(set=s, f=f, speed=speed(f), moves=usable, residual=residual)


def best_plan(data: GameData, a: Battler, d: Battler) -> Plan:
    best, best_key = None, None
    multiscale = d.f.ability == "multiscale"
    for m in a.moves:
        rolls = damage_rolls(data, a.f, d.f, m)
        first = sum(rolls) / len(rolls)
        later = avg_damage(data, a.f, d.f, m, def_full_hp=False) if multiscale else first
        hits = turns_for_hits(a.f, hits_to_ko(d.f.hp, first, later))
        pri = data.moves[m].get("priority", 0)
        key = (hits, -pri, -first, m)
        if best_key is None or key < best_key:
            eff, ab = type_factor(data, data.moves[m]["type"], d.f)
            best_key = key
            best = Plan(m, hits, first, later, rolls[-1], pri, eff * ab)
    if d.f.hp == 1:  # Shedinja: any indirect damage (Toxic, Will-O-Wisp, Stealth Rock ...) is a KO
        for m in a.residual:
            pri = data.moves[m].get("priority", 0)
            key = (1, -pri, -1, m)
            if best_key is None or key < best_key:
                best_key, best = key, Plan(m, 1, 1.0, 1.0, 1, pri, 1.0, residual=True)
    if best is None or best.hits == math.inf:
        return Plan(best.move if best else None, math.inf, 0.0, 0.0, 0, 0, best.eff if best else 0.0)
    return best


def matchup_from(data: GameData, c: Battler, o: Battler) -> Matchup:
    w = MATCHUP_WEIGHTS
    mine, theirs = best_plan(data, c, o), best_plan(data, o, c)
    hp_c, hp_o = c.f.hp, o.f.hp
    first = mine.priority > theirs.priority or (mine.priority == theirs.priority and c.speed > o.speed)

    def wins(my_hits, their_hits):
        return my_hits != math.inf and (my_hits < their_hits or (my_hits == their_hits and first))

    win = wins(mine.hits, theirs.hits)
    switch_pct = 100.0 * theirs.max_first / hp_c
    hp_left = hp_c - theirs.first_avg
    after = hits_to_ko(math.ceil(hp_left), theirs.later_avg, theirs.later_avg) if hp_left > 0 else 0
    win_after = hp_left > 0 and wins(mine.hits, after)
    label = "counter" if (win_after and switch_pct < COUNTER_MAX_PCT) else "check" if win else "bad"

    if mine.hits == math.inf and theirs.hits == math.inf:
        margin = 0
    elif mine.hits == math.inf:
        margin = -w["margin_cap"]
    elif theirs.hits == math.inf:
        margin = w["margin_cap"]
    else:
        margin = max(-w["margin_cap"], min(w["margin_cap"], theirs.hits - mine.hits))
    score = (w["win"] * (1 if win else -1) + w["margin"] * margin
             + w["switch"] * (0.5 - min(switch_pct, 100.0) / 100.0) + w["speed"] * (1 if first else -1))
    return Matchup(cand=c.set, opp=o.set, mine=mine, theirs=theirs, cand_speed=c.speed, opp_speed=o.speed,
                   cand_hp=hp_c, opp_hp=hp_o, cand_first=first, win=win, win_after_switch=win_after,
                   switch_pct=switch_pct, hit_pct=100.0 * mine.first_avg / hp_o,
                   opp_hits_after_switch=after, label=label, score=round(score, 6))


def matchup(data: GameData, cand: PokemonSet, opp: PokemonSet, level: int) -> Matchup:
    return matchup_from(data, battler(data, cand, level), battler(data, opp, level))


# ---------------------------------------------------------------------------------------------
# Hebrew explanation (fixed templates, no LLM). `ltr` wraps English names for the RTL UI.
# ---------------------------------------------------------------------------------------------

def _fmt_eff(x: float) -> str:
    return {4.0: "4", 2.0: "2", 1.0: "1", 0.5: "½", 0.25: "¼"}.get(x, f"{x:g}")


def _hits_he(n: float) -> str:
    if n == math.inf:
        return "לא יכול להפיל"
    return "KO במכה אחת" if n == 1 else f"KO ב-{int(n)} מכות"


def explain_he(data: GameData, m: Matchup, ltr=lambda s: s) -> str:
    """Always covers type (the key move), speed and hits-to-KO, plus the switch-in damage.
    Example: "Earthquake פוגע פי 2 · מהיר יותר (169 מול 135) · KO ב-2 מכות · מקבל עד 38%"."""
    return " · ".join(explain_parts_he(data, m, ltr))


def explain_parts_he(data: GameData, m: Matchup, ltr=lambda s: s) -> list[str]:
    parts = []
    if m.mine.move is None:
        parts.append("אין לו מהלך תוקף")
    else:
        name = ltr(data.moves[m.mine.move]["name"])
        if m.mine.residual:
            parts.append(f"{name} מפיל אותו (יש לו רק 1 HP)")
        elif m.mine.eff == 0:
            parts.append(f"{name} לא משפיע עליו")
        elif m.mine.eff == 1:
            parts.append(f"{name} פוגע רגיל (פי 1)")
        else:
            parts.append(f"{name} פוגע פי {_fmt_eff(m.mine.eff)}")
    if m.mine.priority > m.theirs.priority and m.mine.move:
        parts.append("תוקף ראשון (מהלך עדיפות)")
    elif m.theirs.priority > m.mine.priority and m.theirs.move:
        parts.append(f"היריב תוקף ראשון ({ltr(data.moves[m.theirs.move]['name'])} עדיפות)")
    elif m.cand_speed > m.opp_speed:
        parts.append(f"מהיר יותר ({m.cand_speed} מול {m.opp_speed})")
    elif m.cand_speed < m.opp_speed:
        parts.append(f"איטי יותר ({m.cand_speed} מול {m.opp_speed})")
    else:
        parts.append(f"שוויון מהירות ({m.cand_speed})")
    parts.append(_hits_he(m.mine.hits))
    if m.theirs.move is None or m.theirs.hits == math.inf:
        parts.append("היריב לא פוגע בו")
    else:
        parts.append(f"מקבל עד {min(round(m.switch_pct), 999)}% מ-{ltr(data.moves[m.theirs.move]['name'])}")
    return parts


# ---------------------------------------------------------------------------------------------
# Tab 3 analysis
# ---------------------------------------------------------------------------------------------

@dataclass
class OpponentAnalysis:
    opponents: list[PokemonSet]
    counters: list[list[Matchup]]          # per opponent: best 3 (one variant per species)
    ranking: list[tuple[PokemonSet, float, int, int]]   # (set, total score, wins, counters), top 10
    team: TeamResult
    matrix: list[list[Matchup]]            # team member x opponent
    opp_move_types: list[str]
    pool_species: int
    elapsed: float
    unbeaten: list[str] = field(default_factory=list)   # opponent species no team member beats
    timings: dict = field(default_factory=dict)


def opponent_sets(data: GameData, species_ids: list[str], settings: Settings) -> list[PokemonSet]:
    """The set we assume each opponent uses: the one the engine builds under the current settings
    (base forme; a Mega forme is never assumed)."""
    return [build_set(data, sid, settings) for sid in species_ids]


def opponent_move_types(data: GameData, opps: list[Battler]) -> list[str]:
    return sorted({data.moves[m]["type"] for o in opps for m in o.moves})


def team_objective(data: GameData, by_key: dict, n_opp: int, opp_types: list[str]):
    """Extra objective for build_team: best matchup per opponent member, unbeaten penalty, and shared
    weakness to the move types the opponent uses."""
    tw = TEAM_WEIGHTS
    idx = [data.types.index(t) for t in opp_types]

    def extra(team) -> float:
        if not team:
            return 0.0
        total = 0.0
        rows = [by_key[p.key] for p in team]
        for j in range(n_opp):
            total += tw["best_matchup"] * max(r[j].score for r in rows)
            if not any(r[j].win for r in rows):
                total -= tw["unbeaten"]
        for i in idx:
            weak = sum(1 for p in team if p.defense[i] > 1)
            res = sum(1 for p in team if p.defense[i] < 1)
            if weak >= 2 and weak > res:
                total -= tw["opp_type_weak"] * (weak - res) ** 2
        return total

    return extra


def _best_per_species(items, key):
    best = {}
    for it in items:
        sid = it[0].species if isinstance(it, tuple) else it.cand.species
        if sid not in best or key(it) < key(best[sid]):
            best[sid] = it
    return list(best.values())


def analyze(data: GameData, opponents: list[PokemonSet], candidates: list[PokemonSet], level: int,
            top_counters: int = 3, top_ranking: int = 10) -> OpponentAnalysis:
    """opponents: the assumed opponent sets. candidates: set variants we may pick from (the pool)."""
    t0 = time.perf_counter()
    opp_b = [battler(data, s, level) for s in opponents]
    cands = sorted(candidates, key=lambda s: s.key())
    cand_b = [battler(data, s, level) for s in cands]
    rows = [[matchup_from(data, c, o) for o in opp_b] for c in cand_b]
    by_key = {c.key(): r for c, r in zip(cands, rows)}
    t_mu = time.perf_counter() - t0

    # top counters per opponent member (best variant per species)
    def mu_rank(m: Matchup):  # label, score, then fewer hits / more damage, then species id
        return (LABEL_ORDER[m.label], -m.score, m.mine.hits, -round(m.hit_pct, 6), m.cand.species, m.cand.key())

    counters = []
    for j in range(len(opp_b)):
        col = _best_per_species([r[j] for r in rows], mu_rank)
        counters.append(sorted(col, key=mu_rank)[:top_counters])

    # overall ranking by total matchup score
    totals = [(c, round(sum(m.score for m in r), 6), sum(m.win for m in r), sum(m.label == "counter" for m in r))
              for c, r in zip(cands, rows)]

    def tot_rank(t):
        return (-t[1], t[0].species, t[0].key())

    ranking = sorted(_best_per_species(totals, tot_rank), key=tot_rank)[:top_ranking]

    # the team: balance score + matchup objective, same greedy + swap search
    opp_types = opponent_move_types(data, opp_b)
    keep = {t[0].species for t in ranking}
    for j in range(len(opp_b)):
        col = _best_per_species([r[j] for r in rows], mu_rank)
        keep.update(m.cand.species for m in sorted(col, key=mu_rank)[:KEEP_PER_OPPONENT])
    extra = team_objective(data, by_key, len(opp_b), opp_types)
    team = build_team(data, cands, extra=extra, keep=keep)
    matrix = [by_key[s.key()] for s in team.members]
    unbeaten = [o.species for j, o in enumerate(opponents) if not any(r[j].win for r in matrix)]
    elapsed = time.perf_counter() - t0
    return OpponentAnalysis(opponents=list(opponents), counters=counters, ranking=ranking, team=team,
                            matrix=matrix, opp_move_types=opp_types,
                            pool_species=len({c.species for c in cands}), elapsed=elapsed,
                            unbeaten=unbeaten, timings={"matchups": t_mu, "team": team.elapsed})


__all__ = ["Matchup", "Plan", "matchup", "explain_he", "explain_parts_he", "analyze", "OpponentAnalysis", "COUNTER_MAX_PCT",
           "MATCHUP_WEIGHTS", "TEAM_WEIGHTS"]
