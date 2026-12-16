from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_tab1_demo_builds_six_cards():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert not at.exception
    at.button(key="demo").click().run()
    assert not at.exception
    assert len(at.multiselect(key="my_pokemon").value) >= 6
    at.button(key="build").click().run()
    assert not at.exception
    html = "".join(m.value for m in at.markdown)
    assert html.count('class="poke-card"') == 6
    assert 'class="hm"' in html
    assert [t.label for t in at.tabs] == ["הקבוצה שלי", "קבוצה מאפס", "נגד יריב"]


def test_tab1_selection_and_result_in_session_state():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.button(key="demo").click().run()
    sel = at.session_state["my_selection"]
    assert len(sel) >= 6 and sel == list(at.multiselect(key="my_pokemon").value)
    assert "tab1_result" not in at.session_state  # nothing is computed before the button
    at.button(key="build").click().run()
    first = at.session_state["tab1_result"]
    assert len(first[2].members) == 6
    # an unrelated rerun (another widget) keeps the stored result object, it does not recompute
    at.button(key="demo").click().run()
    assert at.session_state["tab1_result"][2] is first[2]


def _cards(at):
    return "".join(m.value for m in at.markdown).count('class="poke-card"')


def test_tab2_styles_and_must_include():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    assert at.radio(key="t2_style").value == "balance"
    assert at.selectbox(key="t2_must").value == ""
    assert "tab2_result" not in at.session_state
    for style in ("offense", "balance", "stall"):
        at.radio(key="t2_style").set_value(style).run()
        at.button(key="build2").click().run()
        assert not at.exception
        res_settings, inputs, result = at.session_state["tab2_result"]
        assert inputs == (style, "") and len(result.members) == 6
        assert _cards(at) == 6
        assert 'class="hm"' in "".join(m.value for m in at.markdown)
    at.selectbox(key="t2_must").set_value("magikarp").run()
    at.button(key="build2").click().run()
    assert not at.exception
    assert "magikarp" in [m.species for m in at.session_state["tab2_result"][2].members]
    # tab 1 still has no result: tab 2's button never computes tab 1
    assert "tab1_result" not in at.session_state


def test_tab2_must_include_with_mega_on():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.toggle(key="opt_mega").set_value(True).run()
    at.selectbox(key="t2_must").set_value("lopunny").run()
    at.button(key="build2").click().run()
    assert not at.exception
    members = at.session_state["tab2_result"][2].members
    assert "lopunny" in [m.species for m in members]


def test_tab3_demo_opponent_smoke():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    assert "tab3_result" not in at.session_state
    at.button(key="t3_demo").click().run()
    assert not at.exception
    opp = at.multiselect(key="t3_opp").value
    assert len(opp) == 6 and "zapdos" in opp          # a legendary opponent while the toggle is off
    assert "tab3_result" not in at.session_state      # nothing is computed before "נתח יריב"
    at.button(key="t3_go").click().run()
    assert not at.exception
    _settings, inputs, a = at.session_state["tab3_result"]
    assert inputs[0] == tuple(opp) and len(a.team.members) == 6 and a.unbeaten == []
    html = "".join(m.value for m in at.markdown)
    assert html.count('class="opp-head"') == 6
    assert html.count('class="ctr"') == 18             # 3 counters per opponent
    assert html.count('class="poke-card"') == 6
    assert 'class="hm mx"' in html and 'class="rk"' in html
    assert len(at.expander) == 6
    # the other tabs were not computed
    assert "tab1_result" not in at.session_state and "tab2_result" not in at.session_state


def test_tab3_my_pokemon_only():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.checkbox(key="t3_mine").check().run()
    assert any("הקבוצה שלי" in i.value for i in at.info)   # empty selection: points to tab 1
    at.button(key="t3_demo").click().run()
    at.button(key="t3_go").click().run()
    assert not at.exception and "tab3_result" not in at.session_state
    # pick my Pokémon in tab 1, then analyze with "my Pokémon only"
    at.button(key="demo").click().run()
    mine = set(at.session_state["my_selection"])
    at.button(key="t3_go").click().run()
    assert not at.exception
    _s, inputs, a = at.session_state["tab3_result"]
    assert inputs[1] is True and {m.species for m in a.team.members} <= mine


def test_showdown_export_in_every_tab():
    at = AppTest.from_file(str(APP), default_timeout=60)
    at.run()
    at.button(key="demo").click().run()
    at.button(key="build").click().run()
    at.button(key="build2").click().run()
    at.button(key="t3_demo").click().run()
    at.button(key="t3_go").click().run()
    assert not at.exception
    codes = [c.value for c in at.code]
    assert len(codes) == 3  # tab 1, tab 2, tab 3
    results = [at.session_state["tab1_result"][2], at.session_state["tab2_result"][2],
               at.session_state["tab3_result"][2].team]
    for text, res in zip(codes, results):
        assert len(text.split("\n\n")) == len(res.members)
        assert "Level: 50" in text and "Nature" in text
    assert sum(s.value == "העתק לפורמט Showdown" for s in at.subheader) == 3
