"""Cobblemon Team AI — בונה הקבוצות לקובלמון (tabs 1, 2 and 3; the AI only explains)."""
from __future__ import annotations

import streamlit as st

from engine.data_loader import GameData, load_data
from engine.explain import opponent_facts, team_facts
from engine.legality import Settings, allowed_species, opponent_species
from engine.matchup import (analyze, candidate_battlers, matchup_column, opponent_sets, opponent_threats,
                            sorted_candidates)
from engine.scoring import make_profile, style_weights
from engine.search import build_team
from engine.sets import build_candidates
from engine.showdown import export_team
from ui.cards import cards_grid_html, sprite_grid_html
from ui.explain_view import render_explanation
from ui.heatmap import heatmap_html, summary_html
from ui.matchup_view import (MATRIX_LEGEND, assumed_set_html, counters_html, matrix_html, opp_head_html,
                             ranking_html, threats_html, wins_line)
from ui.rtl_css import inject_css, ltr
from ui.sidebar import render_sidebar
from ui.url_state import restore, sync

st.set_page_config(page_title="Cobblemon Team AI", page_icon="⚔️", layout="wide",
                   initial_sidebar_state="collapsed")

# A varied demo selection (filtered to what is allowed under the current settings).
DEMO_SPECIES = ["garchomp", "corviknight", "rotomwash", "toxapex", "volcarona", "dragapult", "blissey",
                "scizor", "gengar", "azumarill", "tyranitar", "gholdengo"]
DEMO_SIZE = 10


@st.cache_resource(show_spinner=False)
def get_data() -> GameData:
    return load_data()


@st.cache_resource(show_spinner=False, max_entries=32)
def get_candidates(settings: Settings, species: tuple[str, ...]):
    return build_candidates(get_data(), list(species), settings)


# session_state keys
MY_POKEMON = "my_pokemon"          # tab 1 multiselect widget value
MY_SELECTION = "my_selection"      # plain copy of the tab 1 selection (Stage 2B reads it as "my Pokémon")
TAB1_RESULT = "tab1_result"        # (settings, inputs, TeamResult) of the last tab 1 build
TAB2_RESULT = "tab2_result"        # (settings, inputs, TeamResult) of the last tab 2 build
TAB3_RESULT = "tab3_result"        # (settings, inputs, OpponentAnalysis) of the last tab 3 analysis
OPP_PICK = "t3_opp"                # tab 3 opponent multiselect

# A varied demo opponent: Ground/Dragon, Ghost/Dragon, Poison/Water, Dark/Steel, Bug/Fire and a
# legendary Electric/Flying (opponents may be legendary even when the legendaries toggle is off).
OPP_DEMO = ["garchomp", "dragapult", "toxapex", "kingambit", "volcarona", "zapdos"]


@st.cache_resource(show_spinner=False, max_entries=32)
def get_opponent_sets(settings: Settings, species: tuple[str, ...]):
    return opponent_sets(get_data(), list(species), settings)


@st.cache_resource(show_spinner=False, max_entries=32)
def get_opponent_threats(settings: Settings, species: tuple[str, ...]):
    return opponent_threats(get_data(), get_opponent_sets(settings, species), settings)


# Speed (Stage 3A): the tab 3 analysis is cached at three levels, all keyed by the settings, so a
# result never changes, it is only reused: the candidates' battle stats per pool, one matchup column
# per opponent (changing one opponent recomputes only its column), and the whole analysis.
@st.cache_resource(show_spinner=False, max_entries=8)
def get_candidate_battlers(settings: Settings, pool: tuple[str, ...]):
    return candidate_battlers(get_data(), sorted_candidates(get_candidates(settings, pool)), settings.level)


@st.cache_resource(show_spinner=False, max_entries=24)
def get_matchup_column(settings: Settings, opp: str, pool: tuple[str, ...]):
    data = get_data()
    o = get_opponent_sets(settings, (opp,))[0]
    threats = get_opponent_threats(settings, (opp,))[0]
    cands = sorted_candidates(get_candidates(settings, pool))
    return matchup_column(data, o, threats, cands, settings.level, get_candidate_battlers(settings, pool))


@st.cache_resource(show_spinner=False, max_entries=8)
def get_analysis(settings: Settings, opp: tuple[str, ...], pool: tuple[str, ...]):
    columns = [get_matchup_column(settings, sid, pool) for sid in opp]
    return analyze(get_data(), get_opponent_sets(settings, opp), get_candidates(settings, pool), settings.level,
                   threats=get_opponent_threats(settings, opp), columns=columns)


def load_demo(allowed: list[str]) -> None:
    allowed_set = set(allowed)
    st.session_state[MY_POKEMON] = [s for s in DEMO_SPECIES if s in allowed_set][:DEMO_SIZE]


EXPORT_HEIGHT = 330  # px


def render_export(data: GameData, members, level: int) -> None:
    """The whole team in Showdown paste format; st.code has a built-in copy button (works on mobile)."""
    st.subheader("העתק לפורמט Showdown")
    st.markdown('<div class="rtl export-help">לחצו על כפתור ההעתקה בפינה של המסגרת. '
                f'<span class="seg">ב-{ltr("Showdown")}</span> פותחים <span class="seg">{ltr("Teambuilder")}</span>, '
                f'בוחרים <span class="seg">{ltr("Import from text")}</span> ומדביקים.</div>', unsafe_allow_html=True)
    # fixed height: the copy button (top corner) stays on screen; the text scrolls inside the box
    st.code(export_team(data, members, level), language=None, height=EXPORT_HEIGHT)


def render_result(data: GameData, result, level: int, title: str, tab: str, note_html: str | None = None,
                  style: str | None = None) -> None:
    """Cards, summary, explanation, heatmap and export of a TeamResult (tabs 1 and 2)."""
    st.subheader(title)
    if note_html:
        st.markdown(f'<div class="rtl">{note_html}</div>', unsafe_allow_html=True)
    st.markdown(cards_grid_html(data, result.members, result.contributions, level), unsafe_allow_html=True)
    profiles = [make_profile(data, s) for s in result.members]
    st.subheader("סיכום")
    st.markdown(summary_html(data, profiles), unsafe_allow_html=True)
    render_explanation(data, tab, team_facts(data, result.members, style))
    st.subheader("מפת חולשות")
    st.caption("כמה נזק כל סוג התקפה עושה לכל חבר בקבוצה (כולל יכולות כמו Levitate). "
               "בטלפון גוללים הצידה: עמודת הסוגים והסיכומים נשארות במקום.")
    st.markdown(heatmap_html(data, profiles), unsafe_allow_html=True)
    st.caption(f"ציון קבוצה: {result.score:.1f} · זמן חישוב: {result.elapsed * 1000:.0f} ms")
    render_export(data, result.members, level)


def tab_my_team(data: GameData, settings: Settings) -> None:
    allowed = allowed_species(data, settings)
    if MY_POKEMON in st.session_state:  # drop picks that the new settings made illegal
        st.session_state[MY_POKEMON] = [s for s in st.session_state[MY_POKEMON] if s in set(allowed)]
    st.markdown("בחרו את הפוקימונים שיש לכם, והמנוע יבנה מהם את הקבוצה הטובה ביותר של עד 6.")
    picked = st.multiselect("הפוקימונים שלי", options=allowed, key=MY_POKEMON,
                            format_func=lambda sid: data.species[sid]["name"],
                            placeholder="חפשו פוקימון באנגלית…")
    st.session_state[MY_SELECTION] = list(picked)
    st.caption("הבחירה שלכם נשמרת בקישור של הדף. שמרו אותו במועדפים כדי לחזור לאותם פוקימונים.")
    note = sync(data)  # the sidebar ran before the tabs, so every saved value is final here
    if note:
        st.caption(f"⚠️ {note}")
    if picked:
        st.markdown(sprite_grid_html(data, picked), unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    c1.button("טען דוגמה", key="demo", on_click=load_demo, args=(allowed,), use_container_width=True)
    build = c2.button("בנה קבוצה", key="build", type="primary", use_container_width=True)

    if build:  # the only place tab 1 recomputes
        if not picked:
            st.warning("בחרו לפחות פוקימון אחד (או לחצו על \"טען דוגמה\").")
            return
        cands = get_candidates(settings, tuple(sorted(picked)))
        st.session_state[TAB1_RESULT] = (settings, tuple(sorted(picked)), build_team(data, cands))

    res = st.session_state.get(TAB1_RESULT)
    if not res:
        return
    res_settings, res_picked, result = res
    if res_settings != settings or res_picked != tuple(sorted(picked)):
        st.info("ההגדרות או הבחירה השתנו — לחצו שוב על \"בנה קבוצה\" כדי לעדכן.")
    if len(result.members) < 6:
        st.info(f"נבחרו רק {len(result.members)} פוקימונים, אז הקבוצה נבנתה מכולם (פחות מ-6).")
    render_result(data, result, res_settings.level, "הקבוצה שלך", "tab1")


STYLE_LABELS = {"offense": "התקפה", "balance": "מאוזן", "stall": "סטול"}
STYLE_HELP = {
    "offense": "פוקימונים חזקים ומהירים: מהלכי עדיפות ו-Setup, כיסוי רחב, פריטי Choice ו-Life Orb.",
    "balance": "כמו בלשונית \"הקבוצה שלי\": הגנה משותפת, כיסוי התקפי וחוזק.",
    "stall": "פוקימונים עמידים עם ריפוי, מלכודות וניקוי מלכודות, מהלכי סטטוס ו-Regenerator.",
}
NONE = ""  # "ללא" in the must-include selectbox


def tab_from_scratch(data: GameData, settings: Settings) -> None:
    allowed = allowed_species(data, settings)
    st.markdown("המנוע בוחר 6 פוקימונים מכל הפוקימונים המותרים בהגדרות, לפי סגנון המשחק שבחרתם.")
    style = st.radio("סגנון", options=list(STYLE_LABELS), index=1, horizontal=True, key="t2_style",
                     format_func=STYLE_LABELS.get)
    st.caption(STYLE_HELP[style])
    if st.session_state.get("t2_must", NONE) not in set(allowed):  # favorite made illegal by settings
        st.session_state["t2_must"] = NONE
    must = st.selectbox("חובה לכלול", options=[NONE] + allowed, key="t2_must",
                        format_func=lambda sid: "ללא" if sid == NONE else data.species[sid]["name"],
                        help="הפוקימון האהוב שלכם ננעל בקבוצה, והמנוע משלים את 5 האחרים.")
    build = st.button("בנה קבוצה", key="build2", type="primary", use_container_width=True)

    inputs = (style, must)
    if build:  # the only place tab 2 recomputes
        with st.spinner("בונה קבוצה…"):
            cands = get_candidates(settings, tuple(sorted(allowed)))
            result = build_team(data, cands, must_include=[must] if must else None,
                                weights=style_weights(style))
        st.session_state[TAB2_RESULT] = (settings, inputs, result)

    res = st.session_state.get(TAB2_RESULT)
    if not res:
        return
    res_settings, res_inputs, result = res
    if res_settings != settings or res_inputs != inputs:
        st.info("ההגדרות, הסגנון או \"חובה לכלול\" השתנו — לחצו שוב על \"בנה קבוצה\" כדי לעדכן.")
    res_style, res_must = res_inputs
    title = f"קבוצה בסגנון {STYLE_LABELS[res_style]}"
    note = None
    if res_must:
        fav = next((m.name for m in result.members if m.species == res_must), None)
        if fav:
            note = f"⭐ נעול בקבוצה: {ltr(fav)}"
    render_result(data, result, res_settings.level, title, "tab2", note, res_style)
    st.caption(f"נבדקו {result.pool_size} פוקימונים מותרים.")


def load_opp_demo(options: list[str]) -> None:
    ok = set(options)
    st.session_state[OPP_PICK] = [s for s in OPP_DEMO if s in ok]


def tab_vs_opponent(data: GameData, settings: Settings) -> None:
    options = opponent_species(data, settings)
    allowed = allowed_species(data, settings)
    if OPP_PICK in st.session_state:  # drop opponents the server list removed
        st.session_state[OPP_PICK] = [s for s in st.session_state[OPP_PICK] if s in set(options)]
    st.markdown("בחרו את הקבוצה של היריב, והמנוע ימצא מי מנצח כל אחד מהם ויבנה קבוצה של 6 נגדו.")
    opp = st.multiselect("קבוצת היריב (1 עד 6)", options=options, key=OPP_PICK, max_selections=6,
                         format_func=lambda sid: data.species[sid]["name"], placeholder="חפשו פוקימון באנגלית…",
                         help="כל הפוקימונים שקיימים בקובלמון, כולל אגדיים ומיתיים. "
                              "המתג של האגדיים משפיע רק על מה שהמנוע ממליץ לכם.")
    if opp:
        st.markdown(sprite_grid_html(data, opp), unsafe_allow_html=True)
    mine_only = st.checkbox("רק הפוקימונים שלי", key="t3_mine",
                            help="המנוע ימליץ רק מתוך הפוקימונים שבחרתם בלשונית \"הקבוצה שלי\".")
    allowed_set = set(allowed)
    my = sorted(s for s in st.session_state.get(MY_SELECTION, []) if s in allowed_set)
    if mine_only and not my:
        st.info("עוד לא בחרתם פוקימונים. עברו ללשונית \"הקבוצה שלי\", בחרו את הפוקימונים שיש לכם, "
                "וחזרו לכאן.")
    c1, c2 = st.columns(2)
    c1.button("טען יריב לדוגמה", key="t3_demo", on_click=load_opp_demo, args=(options,),
              use_container_width=True)
    go = c2.button("נתח יריב", key="t3_go", type="primary", use_container_width=True)

    inputs = (tuple(opp), mine_only, tuple(my) if mine_only else ())
    if go:  # the only place tab 3 recomputes
        if not opp:
            st.warning("בחרו לפחות פוקימון אחד של היריב (או לחצו על \"טען יריב לדוגמה\").")
        elif mine_only and not my:
            st.warning("אין פוקימונים לבחור מהם: בחרו אותם בלשונית \"הקבוצה שלי\" או בטלו את \"רק הפוקימונים שלי\".")
        else:
            with st.spinner("מנתח את היריב…"):
                pool = my if mine_only else allowed
                result = get_analysis(settings, tuple(opp), tuple(sorted(pool)))
            st.session_state[TAB3_RESULT] = (settings, inputs, result)

    res = st.session_state.get(TAB3_RESULT)
    if not res:
        return
    res_settings, res_inputs, a = res
    if res_settings != settings or res_inputs != inputs:
        st.info("ההגדרות, היריב או \"רק הפוקימונים שלי\" השתנו — לחצו שוב על \"נתח יריב\" כדי לעדכן.")
    level = res_settings.level
    n_opp = len(a.opponents)

    st.subheader("מי מנצח כל יריב")
    st.caption("לכל פוקימון של היריב: 3 הפוקימונים הכי טובים נגדו, עם הסבר קצר. "
               "החישוב הוא קרב 1 על 1: הפוקימון שלך משתמש במהלכים מהסט שלו, והיריב במהלך הכי טוב "
               "מתוך המהלכים הנפוצים שלו (רואים אותם בתוך \"הסט המשוער\").")
    # two opponents per row on wide screens (first one on the right, see .st-key-t3_opps in rtl_css);
    # Streamlit stacks the columns on a phone, keeping the order.
    pairs = list(zip(a.opponents, a.counters, a.threats))
    with st.container(key="t3_opps"):
        for i in range(0, len(pairs), 2):
            cols = st.columns(2)
            for col, (o, ctrs, pool) in zip(cols, pairs[i:i + 2]):
                with col, st.container(border=True):
                    st.markdown(opp_head_html(data, o), unsafe_allow_html=True)
                    with st.expander("הסט המשוער של היריב ומהלכים נפוצים"):
                        st.markdown(assumed_set_html(data, o), unsafe_allow_html=True)
                        st.markdown(threats_html(data, o, pool), unsafe_allow_html=True)
                    st.markdown(counters_html(data, ctrs), unsafe_allow_html=True)

    st.subheader("הדירוג הכללי")
    st.caption(f"10 הפוקימונים עם הציון הכולל הכי גבוה נגד כל קבוצת היריב (מתוך {a.pool_species} מועמדים). "
               f"\"מנצח\" = נגד כמה מתוך {n_opp} הוא מנצח 1 על 1.")
    st.markdown(ranking_html(data, a.ranking, n_opp), unsafe_allow_html=True)

    st.subheader("קבוצה נגד היריב הזה")
    team = a.team
    if len(team.members) < 6:
        st.info(f"יש רק {len(team.members)} פוקימונים לבחור מהם, אז הקבוצה נבנתה מכולם (פחות מ-6).")
    if a.unbeaten:
        names = ", ".join(f'<span dir="ltr">{data.species[s]["name"]}</span>' for s in a.unbeaten)
        st.markdown(f'<div class="rtl">⚠️ אף אחד בקבוצה לא מנצח 1 על 1 את: {names}</div>',
                    unsafe_allow_html=True)
    extras = [wins_line(row) for row in a.matrix]
    st.markdown(cards_grid_html(data, team.members, team.contributions, level, extras), unsafe_allow_html=True)
    st.subheader("טבלת התאמות")
    st.caption("שורות: הקבוצה שלך. עמודות: היריב. בטלפון גוללים הצידה: עמודת הקבוצה נשארת במקום.")
    st.markdown(matrix_html(data, a.matrix, a.opponents), unsafe_allow_html=True)
    st.markdown(MATRIX_LEGEND, unsafe_allow_html=True)
    render_explanation(data, "tab3", opponent_facts(data, a))
    st.caption(f"ציון קבוצה: {team.score:.1f} · זמן חישוב: {a.elapsed * 1000:.0f} ms")
    render_export(data, team.members, level)


def main() -> None:
    inject_css()
    data = get_data()
    st.title("Cobblemon Team AI")
    st.markdown('<div class="app-subtitle">בונה הקבוצות לקובלמון</div>', unsafe_allow_html=True)
    if not data.cobblemon_ok:
        st.warning("⚠️ לא הצלחנו לטעון את נתוני קובלמון. משתמשים בנתוני Showdown בלבד: כל הפוקימונים מוצגים "
                   "(גם כאלה שאולי לא קיימים בקובלמון), והמהלכים הם מכל הדורות.")
    restore(data)  # first run of a session: fill the widgets from the page URL
    settings = render_sidebar(data)
    t1, t2, t3 = st.tabs(["הקבוצה שלי", "קבוצה מאפס", "נגד יריב"])
    with t1:
        tab_my_team(data, settings)
    with t2:
        tab_from_scratch(data, settings)
    with t3:
        tab_vs_opponent(data, settings)
    tag = data.meta.get("cobblemon_tag") or "—"
    st.markdown(f'<div class="rtl" style="font-size:0.8rem;opacity:0.6">נתונים: '
                f'<span dir="ltr">Pokémon Showdown · Smogon (pkmn) · Cobblemon {tag}</span></div>',
                unsafe_allow_html=True)


main()
