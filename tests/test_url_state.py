from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from engine.legality import Settings, allowed_species, parse_server_list
from ui.url_state import MAX_URL, decode, default_state, encode, url_length

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def state(**kw):
    return {**default_state(), **kw}


@pytest.mark.parametrize("st_", [
    state(),
    state(my_pokemon=["garchomp", "rotomwash", "mrmime"]),
    state(my_pokemon=["zapdos"], opt_legends=True, opt_mega=True, opt_tera=True, opt_level=100, opt_source="levelup"),
    state(opt_z=True, opt_dmax=True, opt_server="Garchomp, Rotom-Wash, Mr. Mime, Farfetch’d"),
])
def test_round_trip(data, st_):
    params, note = encode(data, st_)
    assert note is None and decode(data, params) == st_
    assert encode(data, decode(data, params))[0] == params


def test_defaults_are_left_out_and_values_need_no_escaping(data):
    assert encode(data, state()) == ({}, None)
    params, _ = encode(data, state(my_pokemon=["garchomp", "rotomwash"], opt_mega=True, opt_level=100))
    assert params == {"p": "garchomp.rotomwash", "o": "m", "lv": "100"}


def test_server_list_keeps_the_same_pokemon(data):
    text = "ninetales\nMr Mime ; GARCHOMP, blabla, Garchomp"
    params, _ = encode(data, state(opt_server=text))
    assert params == {"s": "ninetales.mrmime.garchomp"}
    assert parse_server_list(data, decode(data, params)["opt_server"])[0] == parse_server_list(data, text)[0]


@pytest.mark.parametrize("params", [
    {"p": "nosuchmon..<script>.garchompmega", "o": "xyq7", "lv": "9000", "src": "zzz", "s": "nosuchmon.<b>.."},
    {"p": "zapdos"},                                 # legendary while the toggle is off
    {"p": "", "o": "", "lv": "", "src": "", "s": ""},
    {"p": "א.ב", "lv": "מאה", "unknown": "1"},
])
def test_bad_values_are_ignored(data, params):
    assert decode(data, params) == default_state()


def test_illegal_and_duplicate_picks_are_dropped(data):
    got = decode(data, {"p": "garchomp.zapdos.garchomp.magikarp.toxapex", "s": "garchomp.toxapex"})
    assert got["my_pokemon"] == ["garchomp", "toxapex"]


def test_length_limit(data):
    names = allowed_species(data, Settings())
    server = ", ".join(data.species[s]["name"] for s in names[:300])
    params, note = encode(data, state(my_pokemon=["garchomp"], opt_server=server, opt_mega=True))
    assert params == {"p": "garchomp", "o": "m"} and "רשימת הפוקימונים של השרת" in note
    params, note = encode(data, state(my_pokemon=names, opt_server=server))
    kept = params["p"].split(".")
    assert "s" not in params and kept == names[:len(kept)] and str(len(kept)) in note
    assert MAX_URL - 30 < url_length(params) <= MAX_URL


def _url(at):
    return {k: v[0] if isinstance(v, list) else v for k, v in dict(at.query_params).items()}


def test_app_starts_from_a_url():
    at = AppTest.from_file(APP, default_timeout=30)
    for k, v in {"p": "garchomp.zapdos.nosuchmon", "o": "ml", "lv": "100", "src": "lv", "s": "garchomp.zapdos",
                 "other": "1"}.items():
        at.query_params[k] = v
    at.run()
    assert not at.exception
    assert at.multiselect(key="my_pokemon").value == ["garchomp", "zapdos"]
    assert at.toggle(key="opt_mega").value and at.toggle(key="opt_legends").value and not at.toggle(key="opt_z").value
    assert at.radio(key="opt_level").value == 100 and at.radio(key="opt_source").value == "levelup"
    assert at.text_area(key="opt_server").value == "Garchomp, Zapdos"
    assert not any(k in at.session_state for k in ("tab1_result", "tab2_result", "tab3_result"))  # nothing is built
    assert any("הבחירה שלכם נשמרת בקישור של הדף" in c.value for c in at.caption)
    assert _url(at) == {"p": "garchomp.zapdos", "o": "ml", "lv": "100", "src": "lv", "s": "garchomp.zapdos",
                        "other": "1"}


def test_app_writes_the_url_and_does_not_fight_the_back_button():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert _url(at) == {}
    at.toggle(key="opt_tera").set_value(True).run()
    at.multiselect(key="my_pokemon").set_value(["garchomp"]).run()
    assert _url(at) == {"p": "garchomp", "o": "t"}
    # Back: the browser reruns the script with an older URL. The app must not push the newer one again.
    del at.query_params["p"]
    at.run()
    assert _url(at) == {"o": "t"} and at.multiselect(key="my_pokemon").value == ["garchomp"]
    at.toggle(key="opt_tera").set_value(False).run()     # the next change saves everything again
    assert _url(at) == {"p": "garchomp"}
    at.multiselect(key="my_pokemon").set_value([]).run()
    assert _url(at) == {}
