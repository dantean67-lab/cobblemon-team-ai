"""Remember the user's Pokémon and settings in the page URL.

encode / decode are pure (no Streamlit). restore() and sync() connect them to st.session_state and
st.query_params. Short keys; anything at its default value is left out:

    p    tab 1 selection, species ids joined with "."      p=garchomp.rotomwash
    o    sidebar toggles that are ON, one letter each      o=mt
    lv   level, when it isn't 50                           lv=100
    src  move sources, when not everything                 src=lv
    s    server list, names as ids joined with "."         s=garchomp.rotom

Values are only [a-z0-9.], so nothing is percent-encoded. When the URL would pass MAX_URL characters the
server list is left out first; if the selection alone is still too long, as many picks as fit are kept.
"""
from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlencode

import streamlit as st

from engine.data_loader import GameData, toid
from engine.legality import (MOVE_SOURCE_ALL, MOVE_SOURCE_LEVELUP, Settings, allowed_species, base_allowed,
                             parse_server_list)

MAX_URL = 1800
BASE_URL = "https://cobblemon-team-ai.streamlit.app/?"

PICKS, SERVER = "my_pokemon", "opt_server"           # session_state keys of the widgets
LEVEL, SOURCE = "opt_level", "opt_source"
TOGGLES = {"m": "opt_mega", "z": "opt_z", "d": "opt_dmax", "t": "opt_tera", "l": "opt_legends"}
KEYS = ("p", "o", "lv", "src", "s")

_READY = "_url_ready"        # this session already read the URL
_WRITTEN = "_url_written"    # our parameters as this session last knew them

NOTE_SERVER = ("הקישור ארוך מדי, ולכן רשימת הפוקימונים של השרת לא נשמרה בו. "
               "אחרי רענון הדף צריך להדביק אותה שוב.")
NOTE_PICKS = "הקישור ארוך מדי, ולכן נשמרו בו רק {n} הפוקימונים הראשונים שבחרתם, בלי רשימת השרת."


def default_state() -> dict:
    return {PICKS: [], SERVER: "", LEVEL: 50, SOURCE: MOVE_SOURCE_ALL, **{k: False for k in TOGGLES.values()}}


def _server_names(data: GameData, text: str) -> list[str]:
    """The recognized names of the server list text, as ids (one id per name the user wrote)."""
    names = [n for n in text.replace("\n", ",").replace(";", ",").split(",") if toid(n)]
    return list(dict.fromkeys(toid(n) for n in names if not parse_server_list(data, n)[1]))


def _display_name(data: GameData, key: str) -> str:
    if key in data.species:
        return data.species[key]["name"]
    return next((sp["baseSpecies"] for sp in data.species.values() if toid(sp["baseSpecies"]) == key), key)


def url_length(params: Mapping[str, str]) -> int:
    return len(BASE_URL) + len(urlencode(params))


def encode(data: GameData, state: Mapping) -> tuple[dict[str, str], str | None]:
    """state (session_state keys) -> (query parameters, Hebrew note when something didn't fit)."""
    params: dict[str, str] = {}
    picks = list(state.get(PICKS) or [])
    if picks:
        params["p"] = ".".join(picks)
    toggles = "".join(c for c, key in TOGGLES.items() if state.get(key))
    if toggles:
        params["o"] = toggles
    if int(state.get(LEVEL) or 50) != 50:
        params["lv"] = str(state[LEVEL])
    if state.get(SOURCE) == MOVE_SOURCE_LEVELUP:
        params["src"] = "lv"
    server = _server_names(data, state.get(SERVER) or "")
    if server:
        params["s"] = ".".join(server)
    if url_length(params) <= MAX_URL:
        return params, None
    if params.pop("s", None) and url_length(params) <= MAX_URL:
        return params, NOTE_SERVER
    while url_length(params) > MAX_URL:
        picks.pop()
        params["p"] = ".".join(picks)
    return params, NOTE_PICKS.format(n=len(picks))


def decode(data: GameData, params: Mapping[str, str]) -> dict:
    """Query parameters -> a complete state. Unknown or illegal values are ignored."""
    state = default_state()
    letters = params.get("o", "")
    for c, key in TOGGLES.items():
        state[key] = c in letters
    if params.get("lv") == "100":
        state[LEVEL] = 100
    if params.get("src") == "lv":
        state[SOURCE] = MOVE_SOURCE_LEVELUP
    names = [_display_name(data, k) for k in dict.fromkeys(params.get("s", "").split("."))
             if k and toid(k) == k and not parse_server_list(data, k)[1]]
    state[SERVER] = ", ".join(names)
    settings = Settings(legendaries=state[TOGGLES["l"]], server_list=parse_server_list(data, state[SERVER])[0])
    wanted = [k for k in dict.fromkeys(params.get("p", "").split(".")) if base_allowed(data, k)]
    allowed = set(allowed_species(data, settings)) if wanted else set()
    state[PICKS] = [k for k in wanted if k in allowed]
    return state


def _ours() -> dict[str, str]:
    return {k: st.query_params[k] for k in KEYS if k in st.query_params}


def restore(data: GameData) -> None:
    """Once per session, before any widget is created: fill the widgets from the URL. Builds nothing."""
    if st.session_state.get(_READY):
        return
    st.session_state[_READY] = True
    params = _ours()
    st.session_state[_WRITTEN] = params
    if params:
        for key, value in decode(data, params).items():
            st.session_state[key] = value


def sync(data: GameData) -> str | None:
    """Write the current state to the URL; returns the Hebrew note when something didn't fit.

    Setting st.query_params doesn't rerun the script. The URL is written only when OUR state changed since
    the last write, not when the URL itself did: Streamlit adds a browser-history entry per write and
    reruns on Back, so rewriting there would trap the phone's Back button on this page."""
    params, note = encode(data, {k: st.session_state.get(k, v) for k, v in default_state().items()})
    if params != st.session_state.get(_WRITTEN):
        keep = {k: v for k, v in st.query_params.to_dict().items() if k not in KEYS}
        st.query_params.from_dict({**keep, **params})
        st.session_state[_WRITTEN] = params
    return note


__all__ = ["encode", "decode", "restore", "sync", "default_state", "url_length", "MAX_URL"]
