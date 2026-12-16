"""Stage 3A part 3: the speed-ups must not change any tab 3 result.

tests/fixtures/tab3_reference.json was written BEFORE the optimizations (see tests/tab3_fingerprint.py).
It holds a sha256 over every matchup field of every candidate vs the 6 demo opponents, plus the readable
counters / ranking / team, for three settings combinations. The current code must reproduce it exactly.
"""
from __future__ import annotations

import json

import pytest

from tests.tab3_fingerprint import FIXTURE, SETTINGS, fingerprint

REFERENCE = json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", list(SETTINGS))
def test_tab3_results_identical_to_reference(name):
    assert fingerprint(SETTINGS[name]) == REFERENCE[name]


def test_shared_battlers_and_cached_columns_identical():
    """The app path: candidate battlers built once and shared by every column (as get_matchup_column
    does), and analyze() fed those columns, gives the reference fingerprint too."""
    from engine.matchup import candidate_battlers, matchup_column

    shared = {}

    def columns_fn(data, o, t, cands, level):
        if "b" not in shared:
            shared["b"] = candidate_battlers(data, cands, level)
        return matchup_column(data, o, t, cands, level, shared["b"])

    assert fingerprint(SETTINGS["default"], columns_fn) == REFERENCE["default"]


def test_analyze_with_precomputed_columns_is_identical(data):
    from engine.legality import Settings, allowed_species
    from engine.matchup import (analyze, candidate_battlers, matchup_column, opponent_sets, opponent_threats,
                                sorted_candidates)
    from engine.sets import build_candidates
    from tests.tab3_fingerprint import OPP_DEMO, _mu

    st = Settings()
    cands = build_candidates(data, allowed_species(data, st), st)
    opps = opponent_sets(data, OPP_DEMO, st)
    th = opponent_threats(data, opps, st)
    cb = candidate_battlers(data, sorted_candidates(cands), st.level)
    cols = [matchup_column(data, o, t, sorted_candidates(cands), st.level, cb) for o, t in zip(opps, th)]
    a = analyze(data, opps, cands, st.level, threats=th)
    b = analyze(data, opps, cands, st.level, threats=th, columns=cols)
    assert [[_mu(m) for m in r] for r in a.matrix] == [[_mu(m) for m in r] for r in b.matrix]
    assert [[_mu(m) for m in c] for c in a.counters] == [[_mu(m) for m in c] for c in b.counters]
    assert [(s.key(), t, w, c) for s, t, w, c in a.ranking] == [(s.key(), t, w, c) for s, t, w, c in b.ranking]
