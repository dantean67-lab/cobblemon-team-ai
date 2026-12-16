"""Tab 2 engine: styles are weight dicts passed to the same scoring and search."""
import random
import time

import pytest

from engine import moves as mv
from engine.legality import Settings, allowed_species
from engine.scoring import STYLE_WEIGHTS, STYLES, WEIGHTS, make_profile, style_weights
from engine.search import build_team
from engine.sets import build_candidates
from tests.test_sets_property import _check


@pytest.fixture(scope="module")
def mega_settings():
    return Settings(mega=True)


@pytest.fixture(scope="module")
def mega_candidates(data, mega_settings):
    return build_candidates(data, allowed_species(data, mega_settings), mega_settings)


@pytest.fixture(scope="module")
def style_teams(data, default_candidates):
    return {s: build_team(data, default_candidates, weights=style_weights(s)) for s in STYLES}


def _profiles(data, members, style):
    return [make_profile(data, m, style_weights(style)) for m in members]


def test_balance_is_stage1_weights():
    assert STYLE_WEIGHTS["balance"] == {}
    assert style_weights("balance") == WEIGHTS
    assert all(WEIGHTS[k] == 0 for k in WEIGHTS if k.startswith("style_"))
    for style in STYLES:  # styles only override known weights, never add new engine knobs
        assert set(STYLE_WEIGHTS[style]) <= set(WEIGHTS)


@pytest.mark.parametrize("settings_name", ["default", "all_on"])
def test_every_style_gives_legal_six(data, settings_name, default_settings, default_candidates,
                                     all_on_settings, all_on_candidates):
    settings, cands = ((default_settings, default_candidates) if settings_name == "default"
                       else (all_on_settings, all_on_candidates))
    allowed = set(allowed_species(data, settings))
    for style in STYLES:
        r = build_team(data, cands, weights=style_weights(style))
        assert len(r.members) == 6, style
        assert len({m.species for m in r.members}) == 6, style
        assert {m.species for m in r.members} <= allowed
        assert sum(m.is_mega for m in r.members) <= 1 and sum(m.is_z for m in r.members) <= 1
        for m in r.members:
            _check(data, m, settings)
        # hard requirements kept by every style
        ps = _profiles(data, r.members, style)
        assert any(p.speed_control for p in ps), style
        assert any(p.pivot for p in ps), style


def test_offense_hits_harder_than_stall(data, style_teams):
    def avg_attack(style):
        return sum(p.attack for p in _profiles(data, style_teams[style].members, style)) / 6

    assert avg_attack("offense") > avg_attack("stall")


def test_stall_has_more_recovery_than_offense(data, style_teams):
    def n_recovery(style):
        return sum(p.recovery for p in _profiles(data, style_teams[style].members, style))

    assert n_recovery("stall") > n_recovery("offense")


def test_stall_slow_speed_control_counts(data):
    """Thunder Wave / Trick Room style speed control counts for stall (and balance), not for offense."""
    from engine.sets import build_set
    s = build_set(data, "umbreon", Settings())
    assert "thunderwave" in s.moves and s.bs[5] < WEIGHTS["fast_speed"]
    assert make_profile(data, s, style_weights("stall")).speed_reason == "slow"
    assert make_profile(data, s, style_weights("balance")).speed_control
    assert not make_profile(data, s, style_weights("offense")).speed_control


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("fav", ["magikarp", "blissey", "dragapult", "charizard"])
def test_must_include_always_in_team(data, default_candidates, style, fav):
    r = build_team(data, default_candidates, must_include=[fav], weights=style_weights(style))
    assert fav in [m.species for m in r.members]
    assert len({m.species for m in r.members}) == 6


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("fav", ["charizard", "lopunny", "magikarp", "garchomp"])
def test_must_include_with_mega_on(data, mega_candidates, style, fav):
    r = build_team(data, mega_candidates, must_include=[fav], weights=style_weights(style))
    species = [m.species for m in r.members]
    assert fav in species and len(set(species)) == 6
    assert sum(m.is_mega for m in r.members) <= 1


def test_must_include_may_use_mega_forme(data, mega_candidates):
    r = build_team(data, mega_candidates, must_include=["lopunny"], weights=style_weights("offense"))
    lop = next(m for m in r.members if m.species == "lopunny")
    assert lop.is_mega and lop.form in data.species["lopunny"]["megas"]


@pytest.mark.parametrize("style", STYLES)
def test_styles_deterministic(data, default_candidates, style):
    w = style_weights(style)
    a = build_team(data, default_candidates, must_include=["blissey"], weights=w)
    shuffled = list(default_candidates)
    random.Random(11).shuffle(shuffled)
    b = build_team(data, shuffled, must_include=["blissey"], weights=dict(w))
    assert [m.key() for m in a.members] == [m.key() for m in b.members]
    assert a.score == b.score


def test_styles_under_one_second(data, default_candidates, all_on_candidates):
    for cands in (default_candidates, all_on_candidates):
        for style in STYLES:
            t = time.perf_counter()
            build_team(data, cands, must_include=["magikarp"], weights=style_weights(style))
            assert time.perf_counter() - t < 1.0, style


def test_hazard_removal_ids_exist(data):
    for mid in mv.HAZARD_REMOVAL_MOVES:
        assert mid in data.moves, mid
