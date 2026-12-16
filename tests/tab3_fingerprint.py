"""Fingerprint of the full tab 3 analysis, used to prove the Stage 3A speed-ups changed no result.

tests/fixtures/tab3_reference.json was written by this module (python -m tests.tab3_fingerprint)
from the code BEFORE the optimizations (plain damage_rolls for every move, no caches). It holds a
sha256 of every matchup (every candidate x every demo opponent, all fields) plus the readable top
results, for three settings combinations.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from engine.data_loader import load_data
from engine.legality import MOVE_SOURCE_LEVELUP, Settings, allowed_species
from engine.matchup import analyze, matchup_column, opponent_sets, opponent_threats
from engine.sets import build_candidates

FIXTURE = Path(__file__).parent / "fixtures" / "tab3_reference.json"
OPP_DEMO = ["garchomp", "dragapult", "toxapex", "kingambit", "volcarona", "zapdos"]
SETTINGS = {
    "default": Settings(),
    "all_on": Settings.all_on(),
    "levelup_lv100": Settings(move_source=MOVE_SOURCE_LEVELUP, level=100),
}


def _plan(p) -> list:
    return [p.move, repr(p.hits), repr(p.first_avg), repr(p.later_avg), p.max_first, p.priority, repr(p.eff),
            p.residual]


def _mu(m) -> list:
    return [list(m.cand.key()), m.opp.species, _plan(m.mine), _plan(m.theirs), m.cand_speed, m.opp_speed,
            m.cand_hp, m.opp_hp, m.cand_first, m.win, m.win_after_switch, repr(m.switch_pct), m.switch_move,
            repr(m.hit_pct), repr(m.opp_hits_after_switch), m.label, repr(m.score)]


def fingerprint(settings: Settings, columns_fn=None) -> dict:
    data = load_data()
    cands = sorted(build_candidates(data, allowed_species(data, settings), settings), key=lambda s: s.key())
    opps = opponent_sets(data, OPP_DEMO, settings)
    threats = opponent_threats(data, opps, settings)
    columns = (columns_fn or matchup_column)
    cols = [columns(data, o, t, cands, settings.level) for o, t in zip(opps, threats)]
    h = hashlib.sha256(json.dumps([[_mu(m) for m in col] for col in cols]).encode()).hexdigest()
    a = analyze(data, opps, cands, settings.level, threats=threats)
    return {
        "matchups_sha256": h,
        "threats": [list(t) for t in threats],
        "counters": [[[m.cand.name, m.label, repr(m.score)] for m in c] for c in a.counters],
        "ranking": [[s.name, repr(total), wins, ctr] for s, total, wins, ctr in a.ranking],
        "team": [s.name for s in a.team.members],
        "team_score": repr(a.team.score),
        "matrix_sha256": hashlib.sha256(json.dumps([[_mu(m) for m in r] for r in a.matrix]).encode()).hexdigest(),
        "unbeaten": a.unbeaten,
    }


def all_fingerprints() -> dict:
    return {name: fingerprint(st) for name, st in SETTINGS.items()}


if __name__ == "__main__":
    FIXTURE.write_text(json.dumps(all_fingerprints(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", FIXTURE)
