"""Gen 9 damage formula: a hand-computed case, results confirmed with the official Smogon damage calculator,
immunities, Choice Band, STAB, fixed damage, Speed."""
from dataclasses import replace

import pytest

from engine.damage import MODIFIERS, Fighter, avg_damage, damage_rolls, hits_to_ko, speed
from engine.stats import calc_all


def F(data, sid, level, nature, evs, ability, item=None, types=None):
    sp = data.species[sid]
    return Fighter(sp["name"], tuple(types or sp["types"]), calc_all(sp["bs"], level, evs, nature), ability, item,
                   bool(sp.get("nfe")), level, ())


def test_hand_computed_garchomp_earthquake_vs_toxapex(data):
    """Level 50. Garchomp Adamant 252 Atk, Earthquake (100 BP, Ground) vs Toxapex Bold 252 HP / 252 Def.

    Garchomp Atk  = floor((floor((2*130 + 31 + 252/4) * 50/100) + 5) * 1.1)
                  = floor((floor(354 * 0.5) + 5) * 1.1) = floor(182 * 1.1) = 200
    Toxapex HP    = floor((2*50 + 31 + 63) * 50/100) + 50 + 10 = 97 + 60 = 157
    Toxapex Def   = floor((floor((2*152 + 31 + 63) * 0.5) + 5) * 1.1) = floor(204 * 1.1) = 224
    base          = floor(floor(floor(2*50/5 + 2) * 100 * 200 / 224) / 50) + 2
                  = floor(floor(22 * 20000 / 224) / 50) + 2 = floor(1964 / 50) + 2 = 39 + 2 = 41
    top roll (100%): 41 -> STAB x1.5 = 61.5, Showdown rounds .5 down -> 61 -> Ground vs Poison x2 = 122
    low roll  (85%): floor(41 * 0.85) = 34 -> STAB 51 -> x2 = 102
    So 102 - 122 damage out of 157 HP: always a 2HKO.
    """
    a = F(data, "garchomp", 50, "Adamant", {"atk": 252}, "roughskin")
    d = F(data, "toxapex", 50, "Bold", {"hp": 252, "def": 252}, "regenerator")
    assert a.stats["atk"] == 200 and d.hp == 157 and d.stats["def"] == 224
    rolls = damage_rolls(data, a, d, "earthquake")
    assert rolls[0] == 102 and rolls[-1] == 122 and len(rolls) == 16
    assert hits_to_ko(d.hp, avg_damage(data, a, d, "earthquake"), avg_damage(data, a, d, "earthquake")) == 2


# Results of @smogon/calc 0.12.0 (the Showdown damage calculator), gen 9, no field effects. All 16 rolls.
# Generated with:  calculate(gen, new Pokemon(gen, A, {...}), new Pokemon(gen, D, {...}), new Move(gen, M))
SMOGON_CALC = [
    # "252+ SpA Choice Specs Hydreigon Draco Meteor vs. 252 HP / 252+ SpD Blissey: 198-234 (27.7 - 32.7%)" (level 100)
    (("hydreigon", 100, "Modest", {"spa": 252}, "levitate", "choicespecs"),
     ("blissey", 100, "Calm", {"hp": 252, "spd": 252}, "naturalcure", None), "dracometeor",
     [198, 201, 202, 205, 207, 210, 211, 214, 217, 219, 222, 223, 226, 228, 231, 234]),
    # "252 SpA Life Orb Gengar Shadow Ball vs. 252 HP / 0 SpD Multiscale Dragonite: 45-53 (22.7 - 26.7%)"
    (("gengar", 50, "Timid", {"spa": 252}, "cursedbody", "lifeorb"),
     ("dragonite", 50, "Adamant", {"hp": 252}, "multiscale", None), "shadowball",
     [45, 45, 45, 47, 47, 47, 49, 49, 49, 49, 51, 51, 51, 51, 53, 53]),
    # "-1 252 Atk Choice Band Garchomp Earthquake vs. 252 HP / 0 Def Incineroar: 186-222 (92 - 109.9%)"
    # (the calc was given the -1 Atk by hand; our engine applies Incineroar's Intimidate itself)
    (("garchomp", 50, "Jolly", {"atk": 252}, "roughskin", "choiceband"),
     ("incineroar", 50, "Careful", {"hp": 252, "spd": 252}, "intimidate", None), "earthquake",
     [186, 188, 192, 194, 194, 198, 200, 204, 204, 206, 210, 212, 212, 216, 218, 222]),
    # "252+ Atk Technician Scizor Bullet Punch vs. 4 HP / 0 Def Mamoswine: 134-162 (72 - 87%)"
    (("scizor", 50, "Adamant", {"atk": 252}, "technician", None),
     ("mamoswine", 50, "Jolly", {"hp": 4}, "thickfat", None), "bulletpunch",
     [134, 138, 138, 140, 144, 144, 146, 146, 150, 150, 152, 152, 156, 156, 158, 162]),
    # "252+ Atk Huge Power Azumarill Play Rough vs. 252 HP / 252+ Def Eviolite Chansey: 123-145 (34.4 - 40.6%)"
    (("azumarill", 50, "Adamant", {"atk": 252}, "hugepower", None),
     ("chansey", 50, "Bold", {"hp": 252, "def": 252}, "naturalcure", "eviolite"), "playrough",
     [123, 124, 126, 127, 129, 130, 132, 133, 135, 136, 138, 139, 141, 142, 144, 145]),
    # "252+ SpA Adaptability Porygon-Z Tri Attack vs. 252 HP / 4 SpD Assault Vest Corviknight: 39-47 (19 - 22.9%)"
    (("porygonz", 50, "Modest", {"spa": 252}, "adaptability", None),
     ("corviknight", 50, "Impish", {"hp": 252, "spd": 4}, "pressure", "assaultvest"), "triattack",
     [39, 40, 40, 41, 41, 42, 42, 43, 43, 44, 44, 45, 45, 46, 46, 47]),
    # "252+ Atk Mamoswine Icicle Crash vs. 4 HP / 0 Def Fur Coat Persian-Alola: 60-72 (42.5 - 51%)"
    (("mamoswine", 50, "Adamant", {"atk": 252}, "thickfat", None),
     ("persianalola", 50, "Jolly", {"hp": 4}, "furcoat", None), "iciclecrash",
     [60, 61, 61, 63, 63, 64, 64, 66, 66, 67, 67, 69, 69, 70, 70, 72]),
    # "252+ Def Corviknight Body Press vs. 252 HP / 0 Def Hippowdon: 38-45 (17.6 - 20.9%)"
    (("corviknight", 50, "Impish", {"hp": 252, "def": 252}, "pressure", None),
     ("hippowdon", 50, "Calm", {"hp": 252}, "sandstream", None), "bodypress",
     [38, 38, 39, 39, 40, 40, 40, 41, 41, 42, 42, 43, 43, 44, 44, 45]),
    # "252 SpA Alakazam Psyshock vs. 252 HP / 252+ Def Blissey: 124-147 (34.2 - 40.6%)"
    (("alakazam", 50, "Timid", {"spa": 252}, "magicguard", None),
     ("blissey", 50, "Bold", {"hp": 252, "def": 252}, "naturalcure", None), "psyshock",
     [124, 126, 127, 129, 130, 132, 133, 135, 136, 138, 139, 141, 142, 144, 145, 147]),
]


@pytest.mark.parametrize("atk,dfn,move,expected", SMOGON_CALC, ids=lambda x: x if isinstance(x, str) else None)
def test_matches_smogon_calc(data, atk, dfn, move, expected):
    assert damage_rolls(data, F(data, *atk), F(data, *dfn), move) == expected


def test_ground_into_levitate_is_zero(data):
    chomp = F(data, "garchomp", 50, "Adamant", {"atk": 252}, "roughskin")
    rotom = F(data, "rotomwash", 50, "Bold", {"hp": 252, "def": 252}, "levitate")
    assert damage_rolls(data, chomp, rotom, "earthquake") == [0] * 16
    # same target without Levitate takes damage (Rotom-Wash is Electric/Water: Ground is neutral)
    assert min(damage_rolls(data, chomp, replace(rotom, ability="pressure"), "earthquake")) > 0


def test_choice_band_multiplier(data):
    plain = F(data, "garchomp", 50, "Jolly", {"atk": 252}, "roughskin")
    band = F(data, "garchomp", 50, "Jolly", {"atk": 252}, "roughskin", "choiceband")
    target = F(data, "toxapex", 50, "Bold", {"hp": 252, "def": 252}, "regenerator")
    assert MODIFIERS["choiceband"]["off"] == {"atk": 1.5}
    a, b = avg_damage(data, plain, target, "earthquake"), avg_damage(data, band, target, "earthquake")
    assert 1.45 < b / a < 1.55
    # Choice Band does nothing to special moves
    assert damage_rolls(data, plain, target, "dracometeor") == damage_rolls(data, band, target, "dracometeor")


def test_stab(data):
    """The same Garchomp, once as Dragon/Ground (STAB on Earthquake) and once typeless: x1.5."""
    stab = F(data, "garchomp", 50, "Adamant", {"atk": 252}, "roughskin")
    nostab = F(data, "garchomp", 50, "Adamant", {"atk": 252}, "roughskin", types=("Normal",))
    target = F(data, "blissey", 50, "Bold", {"hp": 252, "def": 252}, "naturalcure")
    a, b = damage_rolls(data, nostab, target, "earthquake"), damage_rolls(data, stab, target, "earthquake")
    assert all(abs(y - 1.5 * x) <= 1 for x, y in zip(a, b))
    adapt = F(data, "garchomp", 50, "Adamant", {"atk": 252}, "adaptability")
    assert all(abs(z - 2 * x) <= 1 for x, z in zip(a, damage_rolls(data, adapt, target, "earthquake")))


@pytest.mark.parametrize("level", [50, 100])
def test_seismic_toss_and_night_shade_equal_level(data, level):
    blissey = F(data, "blissey", level, "Bold", {"hp": 252, "def": 252}, "naturalcure")
    chomp = F(data, "garchomp", level, "Jolly", {"atk": 252}, "roughskin", "choiceband")
    gengar = F(data, "gengar", level, "Timid", {"spa": 252}, "cursedbody", "lifeorb")
    assert damage_rolls(data, blissey, chomp, "seismictoss") == [level] * 16
    assert damage_rolls(data, gengar, chomp, "nightshade") == [level] * 16   # Life Orb doesn't change it
    assert damage_rolls(data, blissey, gengar, "seismictoss") == [0] * 16   # Fighting can't hit Ghost
    assert damage_rolls(data, gengar, blissey, "nightshade") == [0] * 16    # Ghost can't hit Normal


def test_multiscale_only_at_full_hp(data):
    gengar = F(data, "gengar", 50, "Timid", {"spa": 252}, "cursedbody")
    nite = F(data, "dragonite", 50, "Adamant", {"hp": 252}, "multiscale")
    full = avg_damage(data, gengar, nite, "shadowball")
    hurt = avg_damage(data, gengar, nite, "shadowball", def_full_hp=False)
    assert 1.9 < hurt / full < 2.1


def test_speed_with_choice_scarf(data):
    s = F(data, "garchomp", 50, "Jolly", {"spe": 252}, "roughskin")
    scarf = F(data, "garchomp", 50, "Jolly", {"spe": 252}, "roughskin", "choicescarf")
    # Spe = floor((floor((2*102 + 31 + 63) * 0.5) + 5) * 1.1) = floor(154 * 1.1) = 169
    assert speed(s) == 169
    assert speed(scarf) == 253      # floor(169 * 1.5)


def test_hits_to_ko():
    assert hits_to_ko(100, 50, 50) == 2
    assert hits_to_ko(100, 34, 34) == 3
    assert hits_to_ko(100, 0, 0) == float("inf")
    assert hits_to_ko(100, 30, 60) == 3   # Multiscale: first hit halved


def test_slow_start_halves_attack_and_speed(data):
    gigas = F(data, "regigigas", 50, "Adamant", {"atk": 252, "spe": 252}, "slowstart")
    normal = F(data, "regigigas", 50, "Adamant", {"atk": 252, "spe": 252}, "pressure")
    target = F(data, "blissey", 50, "Bold", {"hp": 252, "def": 252}, "naturalcure")
    ratio = avg_damage(data, gigas, target, "bodyslam") / avg_damage(data, normal, target, "bodyslam")
    assert 0.45 < ratio < 0.55
    assert speed(gigas) == speed(normal) // 2
