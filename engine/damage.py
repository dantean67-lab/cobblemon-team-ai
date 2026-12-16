"""Gen 9 damage formula (Pokémon Showdown's integer pipeline) and battle Speed.

What is modelled: level, base power, the real Atk/Def/SpA/SpD stats from nature + EVs (IV 31),
the average of the 16 damage rolls, STAB, type effectiveness (typechart.json) with the immunity /
resist abilities in engine/types.py, and the item / ability modifiers in MODIFIERS below.
Fixed-damage moves (data: "damage": "level") deal damage equal to the level.

What is ignored on purpose: weather, terrain, critical hits, secondary effects (burn, stat drops
from Draco Meteor, recoil ...), Tera, accuracy. Variable-power moves (basePower 0 in the data:
Low Kick, Gyro Ball, Heavy Slam, Super Fang ...) use moves.VARIABLE_POWER_DEFAULT. A move with a
2-5 hit range ("multihit": [2, 5]) is counted as 3 hits.

Rounding follows Showdown (sim/battle.ts, sim/battle-actions.ts):
    base   = floor(floor(floor(2*L/5 + 2) * BP * A / D) / 50) + 2
    random = floor(base * r / 100)            r = 85 .. 100 (16 rolls)
    STAB   = modify(x, stab)                  modify() = 4096-based, rounds half down
    type   = x * 2 per weakness, floor(x / 2) per resistance
    final  = modify(x, chained final modifiers)   (Life Orb, Multiscale ...)
    at least 1 damage unless immune.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import moves as mv
from .data_loader import GameData
from .stats import calc_all
from .types import ABILITY_SE_MODIFIERS, ABILITY_TYPE_MODIFIERS, WONDER_GUARD, effectiveness

N_ROLLS = 16
MULTIHIT_RANGE_HITS = 3          # "multihit": [2, 5] is counted as 3 hits
INTIMIDATE_STAGE = -1

# ---------------------------------------------------------------------------------------------
# THE modifier table: every item / ability effect the damage and speed code knows about.
# Keys of each entry:
#   "off":   {stat: x}  the holder's offensive stat, when the move attacks with that stat
#   "def":   {stat: x}  the holder's defensive stat, when the move hits that stat
#   "final": x          final damage modifier when the holder ATTACKS (Life Orb)
#   "final_taken_full_hp": x   final modifier on damage the holder TAKES at full HP (Multiscale)
#   "stab":  x          replaces the 1.5 STAB multiplier (Adaptability)
#   "bp":    (max_bp, x)  base power <= max_bp is multiplied by x (Technician)
#   "speed": x          battle Speed multiplier (Choice Scarf)
#   "foe_atk_stage": n  the opponent's Atk stage when the holder enters (Intimidate)
#   "nfe_only": True    only works if the holder can still evolve (Eviolite)
#   "types": "engine.types"  the effect lives in engine/types.py ABILITY_TYPE_MODIFIERS (immunity /
#                       resistance abilities: Levitate, Thick Fat, Flash Fire ...), applied here too.
# ---------------------------------------------------------------------------------------------
MODIFIERS: dict[str, dict] = {
    # items
    "lifeorb": {"final": 5324 / 4096},
    "choiceband": {"off": {"atk": 1.5}},
    "choicespecs": {"off": {"spa": 1.5}},
    "choicescarf": {"speed": 1.5},
    "assaultvest": {"def": {"spd": 1.5}},
    "eviolite": {"def": {"def": 1.5, "spd": 1.5}, "nfe_only": True},
    # abilities
    "adaptability": {"stab": 2.0},
    "technician": {"bp": (60, 1.5)},
    "hugepower": {"off": {"atk": 2.0}},
    "purepower": {"off": {"atk": 2.0}},
    "furcoat": {"def": {"def": 2.0}},
    "multiscale": {"final_taken_full_hp": 0.5},
    "intimidate": {"foe_atk_stage": INTIMIDATE_STAGE},
    "thickfat": {"types": "engine.types"},
    "levitate": {"types": "engine.types"},
}


def _m4096(x: float) -> int:
    return int(round(x * 4096))


def modify(value: int, mod4096: int) -> int:
    """Showdown battle.modify(): value * mod / 4096, rounded half down."""
    return (value * mod4096 + 2048 - 1) // 4096


def chain(mods: list[float]) -> int:
    """Showdown chainModify(): combine several modifiers into one 4096-based modifier."""
    out = 4096
    for x in mods:
        out = (out * _m4096(x) + 2048) >> 12
    return out


def stage_mult(stage: int) -> float:
    return (2 + stage) / 2 if stage >= 0 else 2 / (2 - stage)


def _entry(key: str | None, holder_species: dict | None = None) -> dict:
    e = MODIFIERS.get(key or "", {})
    if e.get("nfe_only") and not (holder_species or {}).get("nfe"):
        return {}
    return e


@dataclass(frozen=True)
class Fighter:
    """Everything the damage code needs about one battler (a PokemonSet at a level)."""
    name: str
    types: tuple[str, ...]
    stats: dict            # real stats at the level
    ability: str
    item: str | None
    nfe: bool
    level: int
    moves: tuple[str, ...]

    @property
    def hp(self) -> int:
        return self.stats["hp"]


def fighter(data: GameData, s, level: int) -> Fighter:
    """s: a PokemonSet (uses its battle form: Mega forme types / stats when Mega)."""
    return Fighter(name=s.name, types=tuple(s.types), stats=calc_all(s.bs, level, s.evs, s.nature),
                   ability=s.ability, item=s.item, nfe=bool(data.species[s.form].get("nfe")),
                   level=level, moves=tuple(s.moves))


def speed(f: Fighter) -> int:
    spe = f.stats["spe"]
    for key in (f.item, f.ability):
        x = MODIFIERS.get(key or "", {}).get("speed")
        if x:
            spe = math.floor(spe * x)
    return spe


def hits_of(m: dict) -> int:
    h = m.get("multihit")
    if isinstance(h, list):
        return MULTIHIT_RANGE_HITS
    return int(h) if h else 1


def type_factor(data: GameData, move_type: str, defender: Fighter) -> tuple[float, float]:
    """(type-chart effectiveness, defensive ability multiplier for this type).
    The ability multiplier is 0 for immunities (Levitate vs Ground, Flash Fire vs Fire ...)."""
    eff = effectiveness(data, move_type, defender.types)
    ab = defender.ability
    if ab == WONDER_GUARD and eff <= 1:
        return eff, 0.0
    return eff, ABILITY_TYPE_MODIFIERS.get(ab, {}).get(move_type, 1.0)


def _type_steps(x: int, eff: float) -> int:
    """Apply type effectiveness the way Showdown does: double per weakness, halve (floor) per resist."""
    if eff >= 1:
        while eff >= 2:
            x *= 2
            eff /= 2
        return x
    while eff <= 0.5:
        x //= 2
        eff *= 2
    return x


def atk_stage(owner: Fighter, other: Fighter, intimidate: bool) -> int:
    """Atk stage of `owner` after `other` came in (Intimidate)."""
    return _entry(other.ability).get("foe_atk_stage", 0) if intimidate else 0


def damage_rolls(data: GameData, attacker: Fighter, defender: Fighter, move_id: str,
                 intimidate: bool = True, def_full_hp: bool = True) -> list[int]:
    """The 16 damage values (lowest to highest) of one use of the move. All zeros if it can't hurt.
    intimidate: both battlers are on the field, so each one's Intimidate has lowered the other's Atk.
    def_full_hp: the defender is at full HP (Multiscale)."""
    m = data.moves[move_id]
    if not mv.is_damaging(m):
        return [0] * N_ROLLS
    eff, ab_type = type_factor(data, m["type"], defender)
    if eff == 0 or ab_type == 0:
        return [0] * N_ROLLS
    hits = hits_of(m)

    # fixed damage (Seismic Toss, Night Shade: "damage": "level"; Dragon Rage / Sonic Boom: a number)
    fixed = m.get("damage")
    if fixed is not None:
        d = attacker.level if fixed == "level" else int(fixed)
        return [d * hits] * N_ROLLS

    # base power
    bp = m.get("basePower") or mv.VARIABLE_POWER_DEFAULT
    tech = _entry(attacker.ability).get("bp")
    if tech and bp <= tech[0]:
        bp = modify(bp, _m4096(tech[1]))

    # offensive stat (Body Press uses Def, Foul Play uses the target's Atk)
    special = m["category"] == "Special"
    off_key = m.get("overrideOffensiveStat") or ("spa" if special else "atk")
    off_owner = defender if m.get("overrideOffensivePokemon") == "target" else attacker
    attack = off_owner.stats[off_key]
    if off_key == "atk":
        stage = atk_stage(off_owner, defender if off_owner is attacker else attacker, intimidate)
        if stage:
            attack = math.floor(attack * stage_mult(stage))
    off_mods = [x for key in (attacker.item, attacker.ability)
                if (x := _entry(key, {"nfe": attacker.nfe}).get("off", {}).get(off_key))]
    if ab_type != 1:  # Thick Fat / Heatproof / Dry Skin ... (resistance abilities from engine/types.py)
        off_mods.append(ab_type)
    if off_mods:
        attack = modify(attack, chain(off_mods))

    # defensive stat (Psyshock hits Def)
    def_key = m.get("overrideDefensiveStat") or ("spd" if special else "def")
    defense = defender.stats[def_key]
    def_mods = [x for key in (defender.item, defender.ability)
                if (x := _entry(key, {"nfe": defender.nfe}).get("def", {}).get(def_key))]
    if def_mods:
        defense = modify(defense, chain(def_mods))
    defense = max(defense, 1)

    base = math.floor(math.floor(math.floor(2 * attacker.level / 5 + 2) * bp * attack / defense) / 50) + 2

    stab = 1.0
    if m["type"] in attacker.types:
        stab = _entry(attacker.ability).get("stab", 1.5)
    final_mods = []
    x = _entry(attacker.item).get("final")
    if x:
        final_mods.append(x)
    x = _entry(defender.ability).get("final_taken_full_hp")
    if x and def_full_hp:
        final_mods.append(x)
    if eff > 1 and defender.ability in ABILITY_SE_MODIFIERS:  # Filter / Solid Rock / Prism Armor
        final_mods.append(ABILITY_SE_MODIFIERS[defender.ability])
    final4096 = chain(final_mods) if final_mods else 4096

    stab4096 = _m4096(stab)
    # type effectiveness as a power of two: x2 per weakness step, floor-halve per resistance step
    up = down = 0
    e = eff
    while e >= 2:
        up, e = up + 1, e / 2
    while e <= 0.5:
        down, e = down + 1, e * 2
    out = []
    for r in range(100 - N_ROLLS + 1, 101):
        d = base * r // 100
        if stab4096 != 4096:
            d = (d * stab4096 + 2047) // 4096
        d = (d << up) >> down if down == 0 or up == 0 else _type_steps(d, eff)
        if final4096 != 4096:
            d = (d * final4096 + 2047) // 4096
        out.append((d if d > 0 else 1) * hits)
    return out


def avg_damage(data: GameData, attacker: Fighter, defender: Fighter, move_id: str,
               intimidate: bool = True, def_full_hp: bool = True) -> float:
    rolls = damage_rolls(data, attacker, defender, move_id, intimidate, def_full_hp)
    return sum(rolls) / len(rolls)


def hits_to_ko(hp: int, first_hit: float, later_hits: float) -> float:
    """Hits needed to bring hp to 0 when the first hit does first_hit (Multiscale) and the rest later_hits.
    math.inf if the move does no damage."""
    if hp <= 0:
        return 0
    if first_hit <= 0 and later_hits <= 0:
        return math.inf
    if first_hit >= hp:
        return 1
    if later_hits <= 0:
        return math.inf
    return 1 + math.ceil((hp - first_hit) / later_hits - 1e-9)
