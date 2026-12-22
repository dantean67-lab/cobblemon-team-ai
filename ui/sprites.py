"""Pokémon Showdown sprite URLs (gen5 style) with Showdown's sprite-id rules.

Some species have no gen5 sprite. scripts/check_sprites.py (dev tool, needs the network) lists their
sprite ids in data/processed/missing_sprites.json, and img_tag shows a placeholder for them. An inline
onerror can't do this: st.markdown drops event handlers (React error #231)."""
from __future__ import annotations

import html
import json
from functools import lru_cache

from engine.data_loader import PROCESSED, toid

SPRITE_BASE = "https://play.pokemonshowdown.com/sprites/gen5/"
FALLBACK = SPRITE_BASE + "0.png"
MISSING_FILE = PROCESSED / "missing_sprites.json"


@lru_cache(maxsize=1)
def missing_sprites() -> frozenset[str]:
    if not MISSING_FILE.exists():
        return frozenset()
    return frozenset(json.loads(MISSING_FILE.read_text(encoding="utf-8"))["missing"])


def sprite_id(species: dict) -> str:
    """'Charizard-Mega-X' -> 'charizard-megax', 'Mr. Mime' -> 'mrmime', 'Urshifu-Rapid-Strike' -> 'urshifu-rapidstrike'."""
    base = toid(species.get("baseSpecies") or species["name"])
    forme = species.get("forme") or ""
    return f"{base}-{toid(forme)}" if forme else base


def sprite_url(species: dict) -> str:
    """The sprite's own URL, whether it exists or not (used by scripts/check_sprites.py)."""
    return f"{SPRITE_BASE}{sprite_id(species)}.png"


def img_tag(species: dict, alt: str = "", cls: str = "") -> str:
    """alt stays empty where the name is written next to the image (everywhere in this app)."""
    src = FALLBACK if sprite_id(species) in missing_sprites() else sprite_url(species)
    c = f' class="{cls}"' if cls else ""
    return f'<img{c} src="{src}" alt="{html.escape(alt)}" loading="lazy">'
