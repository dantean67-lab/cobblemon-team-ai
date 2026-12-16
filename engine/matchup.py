"""1v1 matchups (one of our candidates vs one opponent) and the tab 3 "beat this opponent" analysis.

A matchup, from the candidate's side:
  * Each side picks its damaging move that needs the fewest hits to KO the other (ties: higher
    priority, then more damage, then move id). Situational moves (Fake Out, Sucker Punch, Focus Punch
    ... engine/moves.py SITUATIONAL_MOVES) and self-KO moves are not used.
  * Turn order: higher move priority first, then higher battle Speed (engine/damage.speed: real Spe
    stat x 1.5 with Choice Scarf). A Speed tie counts as the candidate moving second (conservative).
  * win: the candidate KOs first (fewer hits, or the same number of hits and it moves first).
    A side without a damaging move can't win by damage.
  * Opponent moves: the opponent's THREAT POOL (engine/threats.py: its assumed set's damaging moves +
    its common Smogon moves that are legal in Cobblemon). It uses the best pool move against each
    candidate. The candidate only uses its own set.
  * Switch-in: the candidate first takes one hit of the opponent's hardest-hitting pool move against it
    (highest damage roll, as % of its HP: the "worst" move for the candidate), then the 1v1 starts
    from the HP that is left.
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
from .threats import battle_move, threat_moves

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
    switch_move: str | None   # the opponent move behind switch_pct (its hardest-hitting pool move)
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


def battler(data: GameData, s: PokemonSet, level: int, moves: tuple[str, ...] | None = None) -> Battler:
    """moves: the damaging moves it may use (an opponent's threat pool); default = its own set."""
    f = fighter(data, s, level)
    usable = tuple(m for m in (s.moves if moves is None else moves) if battle_move(data, m))
    residual = tuple(m for m in s.moves if causes_indirect_damage(data.moves[m]))
    return Battler(set=s, f=f, speed=speed(f), moves=usable, residual=residual)


def move_table(data: GameData, a: Battler, d: Battler) -> list[tuple[str, int, float, float]]:
    """Each of a's moves vs d, computed once: (move, highest roll, average first hit, average later hit).
    The later hit differs from the first only against Multiscale (full HP)."""
    multiscale = d.f.ability == "multiscale"
    out = []
    for m in a.moves:
        rolls = damage_rolls(data, a.f, d.f, m)
        first = sum(rolls) / len(rolls)
        later = avg_damage(data, a.f, d.f, m, def_full_hp=False) if multiscale else first
        out.append((m, rolls[-1], first, later))
    return out


def best_plan(data: GameData, a: Battler, d: Battler, table: list | None = None) -> Plan:
    best, best_key = None, None
    for m, top, first, later in (move_table(data, a, d) if table is None else table):
        hits = turns_for_hits(a.f, hits_to_ko(d.f.hp, first, later))
        pri = data.moves[m].get("priority", 0)
        key = (hits, -pri, -first, m)
        if best_key is None or key < best_key:
            eff, ab = type_factor(data, data.moves[m]["type"], d.f)
            best_key = key
            best = Plan(m, hits, first, later, top, pri, eff * ab)
    if d.f.hp == 1:  # Shedinja: any indirect damage (Toxic, Will-O-Wisp, Stealth Rock ...) is a KO
        for m in a.residual:
            pri = data.moves[m].get("priority", 0)
            key = (1, -pri, -1, m)
            if best_key is None or key < best_key:
                best_key, best = key, Plan(m, 1, 1.0, 1.0, 1, pri, 1.0, residual=True)
    if best is None or best.hits == math.inf:
        return Plan(best.move if best else None, math.inf, 0.0, 0.0, 0, 0, best.eff if best else 0.0)
    return best


def switch_hit(data: GameData, o: Battler, c: Battler, theirs: Plan,
               table: list | None = None) -> tuple[str | None, int, float]:
    """The opponent move that hits the switching-in candidate hardest: (move, highest roll, average).
    Ties: higher average, then move id. A residual KO plan (1-HP Shedinja) counts as 1 damage."""
    best_key, out = None, (None, 0, 0.0)
    for m, top, avg, _later in (move_table(data, o, c) if table is None else table):
        key = (-top, -avg, m)
        if top > 0 and (best_key is None or key < best_key):
            best_key, out = key, (m, top, avg)
    if theirs.residual and out[1] < theirs.max_first:
        out = (theirs.move, theirs.max_first, theirs.first_avg)
    return out


def matchup_from(data: GameData, c: Battler, o: Battler) -> Matchup:
    w = MATCHUP_WEIGHTS
    their_table = move_table(data, o, c)     # used for both their best move and the switch-in hit
    mine, theirs = best_plan(data, c, o), best_plan(data, o, c, their_table)
    hp_c, hp_o = c.f.hp, o.f.hp
    first = mine.priority > theirs.priority or (mine.priority == theirs.priority and c.speed > o.speed)

    def wins(my_hits, their_hits):
        return my_hits != math.inf and (my_hits < their_hits or (my_hits == their_hits and first))

    win = wins(mine.hits, theirs.hits)
    sw_move, sw_max, sw_avg = switch_hit(data, o, c, theirs, their_table)
    switch_pct = 100.0 * sw_max / hp_c
    hp_left = hp_c - sw_avg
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
                   switch_pct=switch_pct, switch_move=sw_move, hit_pct=100.0 * mine.first_avg / hp_o,
                   opp_hits_after_switch=after, label=label, score=round(score, 6))


def matchup(data: GameData, cand: PokemonSet, opp: PokemonSet, level: int,
            opp_moves: tuple[str, ...] | None = None) -> Matchup:
    """opp_moves: the opponent's threat pool (default: only its own set)."""
    return matchup_from(data, battler(data, cand, level), battler(data, opp, level, opp_moves))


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
    if m.switch_move is None or m.switch_pct == 0:
        parts.append("היריב לא פוגע בו")
    else:
        parts.append(f"מקבל עד {min(round(m.switch_pct), 999)}% מ-{ltr(data.moves[m.switch_move]['name'])}")
    return parts


# ---------------------------------------------------------------------------------------------
# Tab 3 analysis
# ---------------------------------------------------------------------------------------------

@dataclass
class OpponentAnalysis:
    opponents: list[PokemonSet]
    threats: list[tuple[str, ...]]         # per opponent: the threat pool used in the calculation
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


def opponent_threats(data: GameData, opponents: list[PokemonSet], settings: Settings) -> list[tuple[str, ...]]:
    """Each opponent's threat pool (engine/threats.py) under the current move-source setting."""
    return [threat_moves(data, s, settings) for s in opponents]


def default_threats(data: GameData, opponents: list[PokemonSet]) -> list[tuple[str, ...]]:
    """Only the assumed set's damaging moves (no threat pool)."""
    return [tuple(m for m in s.moves if battle_move(data, m)) for s in opponents]


def sorted_candidates(candidates: list[PokemonSet]) -> list[PokemonSet]:
    """The candidate order every matchup column uses."""
    return sorted(candidates, key=lambda s: s.key())


def candidate_battlers(data: GameData, candidates: list[PokemonSet], level: int) -> list[Battler]:
    """Stats, Speed and usable moves of every candidate, built once (reused for every opponent)."""
    return [battler(data, c, level) for c in candidates]


def matchup_column(data: GameData, opp: PokemonSet, threats: tuple[str, ...], candidates: list[PokemonSet],
                   level: int, cand_battlers: list[Battler] | None = None) -> list[Matchup]:
    """Every candidate (in the given order) against one opponent using its threat pool.
    cand_battlers: candidate_battlers(data, candidates, level), when already built."""
    o = battler(data, opp, level, threats)
    cb = cand_battlers if cand_battlers is not None else candidate_battlers(data, candidates, level)
    return [matchup_from(data, c, o) for c in cb]


def opponent_move_types(data: GameData, opps: list[Battler]) -> list[str]:
    return sorted({data.moves[m]["type"] for o in opps for m in o.moves})


def team_objective(data: GameData, by_key: dict, n_opp: int, opp_types: list[str]):
    """Extra objective for build_team: best matchup per opponent member, unbeaten penalty, and shared
    weakness to the move types the opponent uses."""
    tw = TEAM_WEIGHTS
    idx = [data.types.index(t) for t in opp_types]
    # per candidate: (matchup scores, wins) as plain tuples, read many times by the search
    tables = {k: (tuple(m.score for m in r), tuple(m.win for m in r)) for k, r in by_key.items()}

    def extra(team) -> float:
        if not team:
            return 0.0
        total = 0.0
        rows = [tables[p.key] for p in team]
        for j in range(n_opp):
            total += tw["best_matchup"] * max(r[0][j] for r in rows)
            if not any(r[1][j] for r in rows):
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
            top_counters: int = 3, top_ranking: int = 10,
            threats: list[tuple[str, ...]] | None = None,
            columns: list[list[Matchup]] | None = None) -> OpponentAnalysis:
    """opponents: the assumed opponent sets. candidates: set variants we may pick from (the pool).
    threats: per opponent, the moves it may use (opponent_threats); default = only its assumed set.
    columns: per opponent, matchup_column(...) for these same candidates, when already computed (cache)."""
    t0 = time.perf_counter()
    if threats is None:
        threats = default_threats(data, opponents)
    cands = sorted_candidates(candidates)
    if columns is None:
        cb = candidate_battlers(data, cands, level)
        columns = [matchup_column(data, o, t, cands, level, cb) for o, t in zip(opponents, threats)]
    opp_b = [battler(data, s, level, t) for s, t in zip(opponents, threats)]
    assert all(len(col) == len(cands) for col in columns), "columns must match the candidates"
    rows = [list(r) for r in zip(*columns)] if columns else [[] for _ in cands]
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
    return OpponentAnalysis(opponents=list(opponents), threats=[o.moves for o in opp_b], counters=counters, ranking=ranking, team=team,
                            matrix=matrix, opp_move_types=opp_types,
                            pool_species=len({c.species for c in cands}), elapsed=elapsed,
                            unbeaten=unbeaten, timings={"matchups": t_mu, "team": team.elapsed})


__all__ = ["Matchup", "Plan", "matchup", "opponent_threats", "explain_he", "explain_parts_he", "analyze", "OpponentAnalysis", "COUNTER_MAX_PCT",
           "MATCHUP_WEIGHTS", "TEAM_WEIGHTS"]
