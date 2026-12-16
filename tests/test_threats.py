"""Stage 3A part 1: the opponent threat pool (engine/threats.py) and its effect on tab 3 labels."""
from __future__ import annotations

import pytest

from engine.damage import damage_rolls, fighter
from engine.legality import MOVE_SOURCE_LEVELUP, Settings, legal_moves, opponent_species
from engine.matchup import analyze, default_threats, matchup, opponent_sets, opponent_threats
from engine.sets import build_set
from engine.threats import THREAT_MIN_USAGE, battle_move, threat_moves, threat_pool

DEMO = ["garchomp", "dragapult", "toxapex", "kingambit", "volcarona", "zapdos"]
SETTINGS = [Settings(), Settings(move_source=MOVE_SOURCE_LEVELUP), Settings.all_on()]


def _sample(data, settings, step=7):
    """Every 7th opponent species plus the demo team (keeps the test fast but covers ~150 species)."""
    ids = opponent_species(data, settings)
    return sorted(set(ids[::step]) | set(DEMO) | {"togetic", "shedinja", "slaking"})


@pytest.mark.parametrize("settings", SETTINGS, ids=["all-moves", "levelup", "all-on"])
def test_pool_contains_set_moves_and_is_legal(data, settings):
    for sid in _sample(data, settings):
        s = build_set(data, sid, settings)
        pool = threat_pool(data, s, settings)
        moves = [t.move for t in pool]
        assert len(moves) == len(set(moves)), sid
        # every damaging move of the assumed set that the battle model uses is in the pool
        for m in s.moves:
            if battle_move(data, m):
                assert m in moves, (sid, m)
        legal = set(legal_moves(data, sid, settings))
        for t in pool:
            assert t.move in legal, (sid, t.move)          # legal in Cobblemon under this move source
            assert battle_move(data, t.move), (sid, t.move)  # damaging and used by the 1v1 model
            if t.source == "usage":
                assert t.usage is not None and t.usage >= THREAT_MIN_USAGE


@pytest.mark.parametrize("settings", SETTINGS[:2], ids=["all-moves", "levelup"])
def test_every_common_legal_move_is_in_the_pool(data, settings):
    for sid in _sample(data, settings):
        usage = data.usage.get(sid, {}).get("moves", {})
        if not usage:
            continue
        s = build_set(data, sid, settings)
        moves = threat_moves(data, s, settings)
        legal = set(legal_moves(data, sid, settings))
        for m, pct in usage.items():
            if pct >= THREAT_MIN_USAGE and m in legal and battle_move(data, m):
                assert m in moves, (sid, m, pct)


def test_garchomp_pool_from_usage(data):
    st = Settings()
    g = build_set(data, "garchomp", st)
    pool = threat_pool(data, g, st)
    assert data.usage["garchomp"]["src"] == "gen9nationaldex"
    assert [t.source for t in pool if t.move in g.moves] == ["set"] * len([t for t in pool if t.move in g.moves])
    # Stone Edge (Rock) is a common Garchomp move and legal in Cobblemon: the coverage the old model missed
    assert data.usage["garchomp"]["moves"]["stoneedge"] >= THREAT_MIN_USAGE
    assert "stoneedge" in {t.move for t in pool if t.source == "usage"}


def test_no_usage_data_falls_back_to_stab_and_coverage(data):
    st = Settings()
    sid = "togetic"
    assert not data.usage.get(sid)  # no Smogon usage for Togetic in the current data
    s = build_set(data, sid, st)
    pool = threat_pool(data, s, st)
    moves = [t.move for t in pool]
    # every type has a STAB move (from the set or added), and a coverage move was added
    for t in s.types:
        assert any(data.moves[m]["type"] == t for m in moves), t
    added = [t for t in pool if t.source in ("stab", "coverage")]
    assert all(t.usage is None for t in pool)
    assert any(t.source == "coverage" for t in added)
    assert all(data.moves[t.move]["type"] not in s.types for t in added if t.source == "coverage")


def test_togetic_is_no_longer_a_counter_to_garchomp(data):
    """The Stage 2B review problem: with only its assumed set (Earthquake, Outrage, Swords Dance,
    Stealth Rock) Garchomp has nothing that hurts Togetic (Fairy/Flying: immune to Ground and Dragon),
    so Togetic was labelled a Counter. With the threat pool, the data says Garchomp's common legal
    moves include Stone Edge (Rock, super effective on Flying). The test finds such a move from the data
    instead of hard-coding it, then checks the label is no longer Counter."""
    st = Settings()
    g = opponent_sets(data, ["garchomp"], st)[0]
    tog = build_set(data, "togetic", st)
    pool = threat_moves(data, g, st)
    gf, tf = fighter(data, g, st.level), fighter(data, tog, st.level)
    big = [m for m in pool if 100 * damage_rolls(data, gf, tf, m)[-1] / tf.hp >= 35]
    old = matchup(data, tog, g, st.level, default_threats(data, [g])[0])
    new = matchup(data, tog, g, st.level, pool)
    assert old.label == "counter"           # the old, unrealistic result
    if big:                                 # current data: Stone Edge / Fire Fang-style coverage exists
        assert new.label != "counter"
        assert new.switch_move in big
        assert new.switch_pct >= 35
    else:                                   # (if the data ever changes so nothing hits hard, still a counter)
        assert new.label == "counter"
    # switch-in damage is the WORST pool move for Togetic (highest roll)
    worst = max(damage_rolls(data, gf, tf, m)[-1] for m in pool)
    assert round(new.switch_pct, 6) == round(100 * worst / tf.hp, 6)


def test_demo_counters_use_the_pool(data):
    st = Settings()
    from engine.legality import allowed_species
    from engine.sets import build_candidates
    cands = build_candidates(data, allowed_species(data, st), st)
    opps = opponent_sets(data, DEMO, st)
    threats = opponent_threats(data, opps, st)
    a = analyze(data, opps, cands, st.level, threats=threats)
    b = analyze(data, opps, cands, st.level, threats=opponent_threats(data, opps, st))
    garchomp_top = [m.cand.species for m in a.counters[0]]
    assert "togetic" not in garchomp_top and "togekiss" not in garchomp_top
    for c in a.counters[0]:  # every listed answer survives the hardest-hitting move of the pool
        assert c.switch_move in threats[0]
        if c.label == "counter":
            assert c.switch_pct < 35
    # deterministic
    assert [[m.cand.key() for m in c] for c in a.counters] == [[m.cand.key() for m in c] for c in b.counters]
    assert [s.key() for s in a.team.members] == [s.key() for s in b.team.members]
    assert a.threats == threats


def test_pool_is_deterministic(data):
    st = Settings()
    for sid in DEMO + ["togetic"]:
        s = build_set(data, sid, st)
        assert threat_pool(data, s, st) == threat_pool(data, build_set(data, sid, st), st)
