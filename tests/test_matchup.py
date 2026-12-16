"""1v1 matchups and the tab 3 "beat this opponent" analysis."""
import math
import random
import time

import pytest

from engine.legality import Settings, allowed_species, is_legendary, opponent_species
from engine.matchup import opponent_threats, COUNTER_MAX_PCT, analyze, explain_he, matchup, opponent_sets
from engine.sets import build_candidates, build_set

DEMO_OPP = ["garchomp", "dragapult", "toxapex", "kingambit", "volcarona", "zapdos"]


def _m(data, a, b, settings=None):
    s = settings or Settings()
    return matchup(data, build_set(data, a, s), build_set(data, b, s), s.level)


# ---------------------------------------------------------------------------------------------
# three clear-cut matchups
# ---------------------------------------------------------------------------------------------

def test_fast_ground_attacker_beats_slow_pure_electric(data):
    """Garchomp (base Spe 102, Jolly) vs Ampharos (pure Electric, base Spe 55): Garchomp is faster and its
    STAB Earthquake is super-effective on a pure Electric type with average Def -> it moves first and
    OHKOs, so Ampharos never gets to attack. Clear-cut win (a Check: Dazzling Gleam hurts on a switch-in)."""
    m = _m(data, "garchomp", "ampharos")
    assert m.mine.move == "earthquake" and m.mine.eff == 2
    assert m.cand_first and m.cand_speed > m.opp_speed
    assert m.mine.hits == 1 and m.win and m.label in ("counter", "check")
    text = explain_he(data, m)
    assert "Earthquake פוגע פי 2" in text and f"מהיר יותר ({m.cand_speed} מול {m.opp_speed})" in text
    assert "KO במכה אחת" in text
    # and the other way round Ampharos loses
    assert _m(data, "ampharos", "garchomp").label == "bad"


def test_ghost_walls_blissey(data):
    """Blissey's only attack in its set is Seismic Toss (Fighting, fixed damage). Gholdengo is
    Steel/Ghost: Fighting can't touch a Ghost, so Blissey does 0 damage, while Gholdengo's Focus Blast is
    super-effective on Normal. Gholdengo switches in for free and wins -> Counter."""
    m = _m(data, "gholdengo", "blissey")
    assert m.theirs.hits == math.inf and m.switch_pct == 0
    assert m.win and m.label == "counter"
    assert "היריב לא פוגע בו" in explain_he(data, m)


def test_magikarp_loses_to_garchomp(data):
    """Magikarp (BST 200, Flail / Tackle / Bounce / Splash) vs Garchomp: Garchomp is faster and OHKOs, while
    Magikarp needs many hits. Clear-cut loss -> "bad" (בעייתי) with a negative score."""
    m = _m(data, "magikarp", "garchomp")
    assert not m.win and m.label == "bad" and m.score < 0
    assert m.theirs.hits == 1 and m.mine.hits > 3


def test_levitate_changes_the_key_move(data):
    """Rotom-Wash has Levitate: Garchomp's Earthquake can't hit it, so the key move becomes Outrage."""
    m = _m(data, "garchomp", "rotomwash")
    assert m.mine.move == "outrage"


def test_counter_requires_safe_switch(data, default_settings):
    opp = opponent_sets(data, DEMO_OPP, default_settings)
    cands = build_candidates(data, ["garchomp", "dragonite", "blissey", "gholdengo", "corviknight"], default_settings)
    for c in cands:
        for o in opp:
            m = matchup(data, c, o, 50)
            if m.label == "counter":
                assert m.switch_pct < COUNTER_MAX_PCT and m.win_after_switch and m.win
            elif m.label == "check":
                assert m.win
            else:
                assert not m.win


def test_explanation_always_has_type_speed_and_ko(data, default_settings):
    for a, b in [("garchomp", "toxapex"), ("blissey", "gengar"), ("dragapult", "kingambit"), ("magikarp", "magikarp")]:
        text = explain_he(data, _m(data, a, b))
        assert "פי" in text or "לא משפיע" in text or "אין לו מהלך" in text     # type
        assert any(w in text for w in ("מהיר", "איטי", "שוויון", "עדיפות"))   # speed
        assert "KO" in text or "לא יכול להפיל" in text                       # hits to KO


# ---------------------------------------------------------------------------------------------
# tab 3 analysis
# ---------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def demo_analysis(data, default_settings, default_candidates):
    opp = opponent_sets(data, DEMO_OPP, default_settings)
    return analyze(data, opp, default_candidates, default_settings.level)


def test_team_covers_every_opponent(demo_analysis):
    a = demo_analysis
    assert len(a.team.members) == 6 and len({m.species for m in a.team.members}) == 6
    assert a.unbeaten == []
    for j in range(len(a.opponents)):
        assert any(row[j].win for row in a.matrix)
    assert len(a.matrix) == 6 and all(len(r) == 6 for r in a.matrix)


def test_counters_and_ranking_shape(demo_analysis):
    a = demo_analysis
    assert len(a.counters) == 6
    for col in a.counters:
        assert len(col) == 3 and len({m.cand.species for m in col}) == 3
    assert len(a.ranking) == 10 and len({r[0].species for r in a.ranking}) == 10
    assert [r[1] for r in a.ranking] == sorted((r[1] for r in a.ranking), reverse=True)


def test_my_pokemon_only(data, default_settings):
    mine = ["garchomp", "blissey", "corviknight", "gengar", "azumarill", "scizor", "tyranitar", "rotomwash"]
    cands = build_candidates(data, mine, default_settings)
    a = analyze(data, opponent_sets(data, DEMO_OPP, default_settings), cands, 50)
    assert {m.species for m in a.team.members} <= set(mine) and len(a.team.members) == 6
    assert all(r[0].species in mine for r in a.ranking)
    assert all(m.cand.species in mine for col in a.counters for m in col)
    # fewer than 6: build with what is there
    small = build_candidates(data, mine[:4], default_settings)
    b = analyze(data, opponent_sets(data, DEMO_OPP, default_settings), small, 50)
    assert sorted(m.species for m in b.team.members) == sorted(mine[:4])
    assert len(b.ranking) == 4


def test_legendaries_toggle_limits_recommendations_not_opponents(data, default_settings, default_candidates):
    assert "zapdos" not in allowed_species(data, default_settings)        # toggle off
    assert "zapdos" in opponent_species(data, default_settings)           # still a possible opponent
    opp = opponent_sets(data, ["zapdos", "mewtwo", "lugia"], default_settings)
    a = analyze(data, opp, default_candidates, 50)
    picked = [m.species for m in a.team.members] + [r[0].species for r in a.ranking] + \
             [m.cand.species for col in a.counters for m in col]
    assert not any(is_legendary(data.species[s]) for s in picked)
    on = Settings(legendaries=True)
    assert "zapdos" in allowed_species(data, on)


def test_server_list_limits_opponents(data):
    s = Settings(server_list=frozenset({"garchomp", "zapdos"}))
    assert opponent_species(data, s) == ["garchomp", "zapdos"]


def test_deterministic(data, default_settings, default_candidates, demo_analysis):
    shuffled = list(default_candidates)
    random.Random(5).shuffle(shuffled)
    b = analyze(data, opponent_sets(data, DEMO_OPP, default_settings), shuffled, 50)
    a = demo_analysis
    assert [m.key() for m in a.team.members] == [m.key() for m in b.team.members]
    assert a.team.score == b.team.score
    assert [[m.cand.key() for m in col] for col in a.counters] == [[m.cand.key() for m in col] for col in b.counters]
    assert [(r[0].key(), r[1]) for r in a.ranking] == [(r[0].key(), r[1]) for r in b.ranking]


@pytest.mark.parametrize("which", ["default", "all_on"])
def test_under_one_second(data, which, default_settings, default_candidates, all_on_settings, all_on_candidates):
    settings, cands = ((default_settings, default_candidates) if which == "default"
                       else (all_on_settings, all_on_candidates))
    opp = opponent_sets(data, DEMO_OPP, settings)
    threats = opponent_threats(data, opp, settings)   # the app path: opponents use their threat pools
    t = time.perf_counter()
    analyze(data, opp, cands, settings.level, threats=threats)
    assert time.perf_counter() - t < 1.0


def test_one_hp_battler_is_ko_by_indirect_damage(data):
    """Shedinja (1 HP, Wonder Guard) can't be hit by Toxapex's Gunk Shot or Kingambit's attacks, but Toxapex
    carries Toxic: any indirect damage is a KO for a 1-HP Pokémon, so Toxapex wins. Kingambit's set has no
    such move, so there Shedinja still walls it."""
    m = _m(data, "shedinja", "toxapex")
    assert m.theirs.residual and m.theirs.move == "toxic" and m.theirs.hits == 1
    assert m.label == "bad"
    assert _m(data, "shedinja", "kingambit").theirs.hits == math.inf


def test_truant_attacks_every_other_turn(data):
    from dataclasses import replace

    from engine.damage import turns_for_hits
    from engine.matchup import battler
    b = battler(data, build_set(data, "slaking", Settings()), 50)
    assert b.f.ability == "truant"
    assert [turns_for_hits(b.f, h) for h in (1, 2, 3)] == [1, 3, 5]
    assert turns_for_hits(replace(b.f, ability="pressure"), 3) == 3
