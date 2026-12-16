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
