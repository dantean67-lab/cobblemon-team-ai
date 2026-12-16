"""Stage 3A part 2: Showdown paste export (engine/showdown.py)."""
from __future__ import annotations

from dataclasses import replace

from engine.legality import Settings, legal_abilities
from engine.search import build_team
from engine.sets import build_candidates, build_set
from engine.showdown import export_set, export_team


def test_exact_text_for_garchomp(data):
    s = build_set(data, "garchomp", Settings())
    # the set the engine builds today (Smogon "Offensive Swords Dance", cleaned to Cobblemon legality)
    assert (s.item, s.ability, s.nature, s.moves) == ("lifeorb", "roughskin", "Jolly",
                                                      ["swordsdance", "earthquake", "outrage", "stealthrock"])
    assert export_set(data, s, 50) == (
        "Garchomp @ Life Orb\n"
        "Ability: Rough Skin\n"
        "Level: 50\n"
        "EVs: 252 Atk / 4 SpD / 252 Spe\n"
        "Jolly Nature\n"
        "- Swords Dance\n"
        "- Earthquake\n"
        "- Outrage\n"
        "- Stealth Rock"
    )


def test_level_is_the_chosen_level(data):
    s = build_set(data, "garchomp", Settings(level=100))
    assert "\nLevel: 100\n" in export_set(data, s, 100)


def test_six_members_give_six_blocks(data, default_candidates):
    team = build_team(data, default_candidates)
    assert len(team.members) == 6
    text = export_team(data, team.members, 50)
    blocks = text.split("\n\n")
    assert len(blocks) == 6
    for s, b in zip(team.members, blocks):
        lines = b.split("\n")
        assert lines[0].startswith(data.species[s.species]["name"])
        assert sum(1 for ln in lines if ln.startswith("- ")) == len(s.moves)
        assert "" not in lines and "IVs" not in b
    assert not text.startswith("\n") and not text.endswith("\n")


def test_mega_uses_base_species_and_its_stone(data):
    st = Settings(mega=True)
    megas = [c for c in build_candidates(data, ["charizard", "garchomp"], st) if c.is_mega]
    assert megas
    for s in megas:
        first, ability = export_set(data, s, 50).split("\n")[:2]
        base = data.species[s.species]["name"]
        assert first == f"{base} @ {data.items[s.item]['name']}"
        assert "Mega" not in first.split(" @ ")[0]
        assert data.items[s.item].get("megaStone")
        # Showdown checks the ability against the base forme
        legal_names = {data.abilities[a]["name"] for a in legal_abilities(data, s.species)}
        assert ability.removeprefix("Ability: ") in legal_names


def test_tera_line_only_when_tera_is_shown(data):
    off = build_set(data, "garchomp", Settings())
    assert off.tera is None and "Tera Type" not in export_set(data, off, 50)
    on = build_set(data, "garchomp", Settings(tera=True))
    assert on.tera
    lines = export_set(data, on, 50).split("\n")
    assert f"Tera Type: {on.tera}" in lines
    assert lines.index(f"Tera Type: {on.tera}") == 3  # after Level, before EVs (Showdown's order)


def test_no_item_no_at_sign(data):
    s = replace(build_set(data, "garchomp", Settings()), item=None)
    assert export_set(data, s, 50).split("\n")[0] == "Garchomp"
