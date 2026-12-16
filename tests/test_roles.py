"""Role labels describe the FINAL set (EVs, nature, move categories), not only base stats."""
from engine.legality import Settings
from engine.sets import attacker_kind, build_set, final_role
from ui.cards import ROLE_HE


def test_dragapult_special_set_is_special_attacker(data):
    s = build_set(data, "dragapult", Settings())
    # the Stage 1 review case: Naive 4 Atk / 252 SpA / 252 Spe, Hex + Dragon Darts + U-turn + Will-O-Wisp
    assert s.nature == "Naive"
    assert s.evs == {"atk": 4, "spa": 252, "spe": 252}
    assert set(s.moves) == {"hex", "dragondarts", "uturn", "willowisp"}
    assert data.species["dragapult"]["bs"][1] > data.species["dragapult"]["bs"][3]  # base Atk > base SpA
    assert s.role == "spec_att"
    assert ROLE_HE[s.role] == "תוקף מיוחד"


def test_dragapult_same_moves_physical_spread_is_physical(data):
    bs = data.species["dragapult"]["bs"]
    moves = ["hex", "dragondarts", "uturn", "willowisp"]
    assert attacker_kind(data, bs, moves, {"atk": 252, "spa": 4, "spe": 252}, "Jolly") == "phys_att"


def test_real_mixed_set_is_mixed_attacker(data):
    bs = data.species["dragapult"]["bs"]
    moves = ["dragondarts", "shadowball", "uturn", "fireblast"]
    role = final_role(data, "phys_att", bs, moves, "infiltrator", {"atk": 128, "spa": 128, "spe": 252}, "Hasty")
    assert role == "mixed_att"
    assert ROLE_HE[role] == "תוקף משולב"


def test_one_category_only_never_mixed(data):
    bs = data.species["garchomp"]["bs"]
    moves = ["earthquake", "outrage", "stoneedge", "swordsdance"]
    # even with SpA EVs, a set with no special attack is a physical attacker
    assert attacker_kind(data, bs, moves, {"atk": 128, "spa": 128, "spe": 252}, "Naive") == "phys_att"


def test_every_role_has_hebrew_label(data, default_candidates):
    for c in default_candidates:
        assert c.role in ROLE_HE


def test_every_speed_reason_has_hebrew_text(data):
    from engine.scoring import make_profile, style_weights
    from ui.cards import SPEED_REASON_HE, why_line
    s = build_set(data, "umbreon", Settings())
    p = make_profile(data, s, style_weights("stall"))
    assert p.speed_reason == "slow" and p.speed_reason in SPEED_REASON_HE
    assert "()" not in why_line({"only_speed": True, "speed_reason": p.speed_reason})
    for reason in ("fast", "scarf", "priority", "move", "slow"):
        assert SPEED_REASON_HE[reason]
