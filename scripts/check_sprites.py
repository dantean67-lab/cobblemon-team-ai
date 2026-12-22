"""Check every sprite id of data/processed/species.json once on Showdown's server (network needed; dev tool
only) and write the ones that don't exist to data/processed/missing_sprites.json.

    python scripts/check_sprites.py

Only a 404 counts as missing. If any URL can't be checked (timeout, 5xx ...) after the retries, nothing is
written, so a bad connection can never turn good sprites into placeholders."""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.data_loader import load_data  # noqa: E402
from ui.sprites import FALLBACK, MISSING_FILE, SPRITE_BASE, sprite_id  # noqa: E402

WORKERS = 6
RETRIES = 3
HEADERS = {"User-Agent": "sprite-check"}
session = requests.Session()


def status(url: str) -> int | str:
    """200, 404, or the last problem after the retries."""
    last: int | str = "?"
    for attempt in range(RETRIES):
        try:
            last = session.head(url, timeout=20, headers=HEADERS, allow_redirects=True).status_code
            if last in (200, 404):
                return last
        except requests.RequestException as e:
            last = type(e).__name__
        time.sleep(1 + attempt)
    return last


def main() -> int:
    ids = sorted({sprite_id(sp) for sp in load_data().species.values()})
    if status(FALLBACK) != 200:
        print("FAIL: the placeholder itself can't be loaded:", FALLBACK)
        return 1
    with ThreadPoolExecutor(WORKERS) as pool:
        result = dict(zip(ids, pool.map(lambda i: status(f"{SPRITE_BASE}{i}.png"), ids)))
    unknown = {i: s for i, s in result.items() if s not in (200, 404)}
    missing = [i for i in ids if result[i] == 404]
    print(f"checked {len(ids)} sprite ids: {len(missing)} missing, {len(unknown)} could not be checked")
    print("missing:", ", ".join(missing) or "-")
    if unknown:
        print("NOT saved, try again later:", unknown)
        return 1
    MISSING_FILE.write_text(json.dumps({"checked": len(ids), "missing": missing}, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
