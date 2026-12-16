"""Pokémon Showdown team export ("paste" format) for the sets the engine built.

One block per member, blocks separated by a blank line:

    Garchomp @ Life Orb
    Ability: Rough Skin
    Level: 50
    Tera Type: Fire            <- only when the card shows a Tera suggestion (set.tera)
    EVs: 252 Atk / 4 SpD / 252 Spe
    Jolly Nature
    - Swords Dance
    - Earthquake
    ...

Line order follows Showdown's own exporter (sim/teams.ts export): name @ item, Ability, Level,
Tera Type, EVs, Nature, IVs, moves. IVs are left out (all 31 is Showdown's default).
A Mega member is written as its BASE species holding the Mega Stone (Showdown Mega Evolves it in
battle), with an ability of the base species: Showdown validates the ability against the base forme.
"""
from __future__ import annotations

from .data_loader import GameData
from .legality import legal_abilities
from .sets import PokemonSet, pick_ability
from .stats import STAT_KEYS

EV_LABEL = {"hp": "HP", "atk": "Atk", "def": "Def", "spa": "SpA", "spd": "SpD", "spe": "Spe"}


def export_ability(data: GameData, s: PokemonSet) -> str:
    """The ability id to export: the set's ability, or for a Mega the base species' ability
    (the set's own ability if the base species can have it, else the usual usage-based pick)."""
    if not s.is_mega:
        return s.ability
    legal = legal_abilities(data, s.species)
    if s.ability in legal or not legal:
        return s.ability
    return pick_ability(data, s.species, legal)


def export_set(data: GameData, s: PokemonSet, level: int) -> str:
    name = data.species[s.species]["name"]  # base species for a Mega
    head = f"{name} @ {data.items[s.item]['name']}" if s.item else name
    ab = export_ability(data, s)
    lines = [head, f"Ability: {data.abilities.get(ab, {}).get('name', ab)}", f"Level: {level}"]
    if s.tera:
        lines.append(f"Tera Type: {s.tera}")
    evs = " / ".join(f"{s.evs[k]} {EV_LABEL[k]}" for k in STAT_KEYS if s.evs.get(k))
    if evs:
        lines.append(f"EVs: {evs}")
    lines.append(f"{s.nature} Nature")
    lines += [f"- {data.moves[m]['name']}" for m in s.moves]
    return "\n".join(lines)


def export_team(data: GameData, members: list[PokemonSet], level: int) -> str:
    return "\n\n".join(export_set(data, s, level) for s in members)


__all__ = ["export_set", "export_team", "export_ability"]
