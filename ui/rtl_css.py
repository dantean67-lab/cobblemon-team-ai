"""RTL + mobile CSS, injected once. RTL is applied to text blocks, labels, tabs and the sidebar only —
never to the whole Streamlit root (that breaks widgets)."""
from __future__ import annotations

import html

import streamlit as st

TYPE_COLORS = {
    "Normal": "#A8A77A", "Fire": "#EE8130", "Water": "#6390F0", "Electric": "#F7D02C", "Grass": "#7AC74C",
    "Ice": "#96D9D6", "Fighting": "#C22E28", "Poison": "#A33EA1", "Ground": "#E2BF65", "Flying": "#A98FF3",
    "Psychic": "#F95587", "Bug": "#A6B91A", "Rock": "#B6A136", "Ghost": "#735797", "Dragon": "#6F35FC",
    "Dark": "#705746", "Steel": "#B7B7CE", "Fairy": "#D685AD", "Stellar": "#40B5A5",
}
DARK_TEXT_TYPES = {"Electric", "Ice", "Ground", "Steel", "Normal", "Grass", "Bug", "Rock", "Fairy", "Flying"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Rubik:wght@400;500;700&display=swap');
html, body, .stApp, .stMarkdown, [data-testid="stMarkdownContainer"], [data-testid="stWidgetLabel"],
.stTabs [role="tab"] p, button p, input, textarea, h1, h2, h3 {
  font-family: 'Rubik', 'Heebo', 'Segoe UI', Arial, sans-serif;
}
/* Hebrew text blocks */
[data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"], .stAlert,
[data-testid="stWidgetLabel"], [data-testid="stHeading"], .rtl { direction: rtl; text-align: right; }
[data-testid="stSidebar"] [data-testid="stSidebarContent"] { direction: rtl; text-align: right; }
[data-testid="stSidebar"] textarea { direction: ltr; text-align: left; }
/* [data-baseweb="tab-list"] no longer exists in Streamlit 1.67: the tab bar is [role="tablist"]. */
.stTabs [role="tablist"] { direction: rtl; gap: 0.25rem; }
.stTabs [role="tab"] { padding: 0.4rem 0.7rem; }
/* Toggles / checkboxes: the Hebrew label stays RTL, but BaseWeb places the switch knob and the
   checkbox mark with physical offsets, so the switch element itself must stay LTR. Under RTL the
   knob sat on the right when OFF (so OFF looked ON) and the ON transform (translateX) pushed it
   outside the track. ([data-testid="stToggle"] does not exist in Streamlit 1.67 — it is stCheckbox.) */
.stRadio [role="radiogroup"], .stCheckbox, [data-testid="stCheckbox"] { direction: rtl; }
/* Streamlit sizes radios to fit-content and pins them to the left: stretch them so they align right. */
[data-testid="stElementContainer"]:has(> .stRadio), .stRadio { width: 100% !important; }
[data-testid="stCheckbox"] label > div:not([data-testid="stWidgetLabel"]) { direction: ltr; }
/* Same class of problem inside the RTL sidebar: keep physically ordered controls LTR. */
[data-testid="stSidebar"] [data-testid="stNumberInputContainer"] { direction: ltr; }
[data-testid="stSidebar"] [data-testid="stMultiSelectTagsContainer"] [data-tag] { direction: ltr; }
.block-container { padding-top: 2.2rem; padding-left: 1rem; padding-right: 1rem; max-width: 1200px; }
.app-subtitle { font-size: 1.15rem; opacity: 0.85; margin-top: -0.6rem; margin-bottom: 0.4rem; }
[dir="ltr"] { unicode-bidi: isolate; }

/* sprite grid under the multiselect */
.sprite-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(76px, 1fr)); gap: 6px; margin: 6px 0 12px; }
.sprite-cell { background: rgba(255,255,255,0.04); border-radius: 10px; text-align: center; padding: 4px 2px; }
.sprite-cell img { width: 64px; height: 64px; image-rendering: pixelated; }
.sprite-cell div { font-size: 0.72rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

/* team cards */
.card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 330px), 1fr)); gap: 12px; direction: rtl; }
.poke-card { background: #1c2230; border: 1px solid #2c3446; border-radius: 14px; padding: 12px; direction: rtl; text-align: right; min-width: 0; }
.pc-head { display: flex; gap: 10px; align-items: center; }
.pc-head img { width: 84px; height: 84px; flex: 0 0 84px; image-rendering: pixelated; background: rgba(255,255,255,0.05); border-radius: 12px; }
.pc-name { font-size: 1.12rem; font-weight: 700; }
.pc-sub { font-size: 0.85rem; opacity: 0.85; margin-top: 2px; }
.role { display: inline-block; background: #2f3b55; border-radius: 999px; padding: 1px 9px; font-size: 0.8rem; margin-top: 4px; }
.badge-row { display: flex; gap: 4px; flex-wrap: wrap; margin-top: 4px; }
.tbadge { display: inline-block; border-radius: 6px; padding: 1px 7px; font-size: 0.74rem; font-weight: 600; color: #fff; direction: ltr; text-shadow: 0 1px 1px rgba(0,0,0,0.35); }
.tbadge.dark { color: #1b1b1b; text-shadow: none; }
.gmax { background: linear-gradient(90deg,#e0245e,#7b2ff7); }
.pc-rows { margin-top: 8px; font-size: 0.9rem; line-height: 1.55; }
.pc-rows b { opacity: 0.75; font-weight: 500; }
.moves { display: grid; grid-template-columns: 1fr 1fr; gap: 5px; margin-top: 8px; }
.move { background: rgba(255,255,255,0.05); border-radius: 8px; padding: 3px 6px; font-size: 0.86rem; direction: ltr; text-align: left;
        border-left: 5px solid #888; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.stats { display: grid; grid-template-columns: repeat(6, 1fr); gap: 3px; margin-top: 6px; direction: ltr; }
.stats div { background: rgba(255,255,255,0.05); border-radius: 6px; text-align: center; font-size: 0.78rem; padding: 2px 0; }
.stats span { display: block; font-size: 0.66rem; opacity: 0.65; }
.why { margin-top: 8px; font-size: 0.86rem; background: rgba(110,160,255,0.10); border-radius: 8px; padding: 5px 8px; }

/* heatmap: only the member columns scroll sideways. The attacking-type column sticks to the right
   edge (RTL start) and the weak / resist totals stick to the left edge. border-collapse: separate is
   needed so sticky cells keep their borders and backgrounds while scrolling. */
.hm-wrap { overflow-x: auto; -webkit-overflow-scrolling: touch; margin: 8px 0; border-radius: 10px; border: 1px solid #2a3142; }
table.hm { border-collapse: separate; border-spacing: 0; font-size: 0.8rem; direction: rtl; min-width: 100%; }
table.hm th, table.hm td { padding: 3px 5px; text-align: center; border-bottom: 1px solid #2a3142; border-left: 1px solid #2a3142; white-space: nowrap; }
table.hm th { background: #1c2230; }
table.hm th img { width: 40px; height: 40px; image-rendering: pixelated; display: block; margin: 0 auto; }
table.hm th .hm-name { font-size: 0.68rem; max-width: 70px; overflow: hidden; text-overflow: ellipsis; direction: ltr; }
table.hm .atk { position: sticky; right: 0; background: #151a24; z-index: 2; box-shadow: -3px 0 4px rgba(0,0,0,0.35); }
table.hm .tot { position: sticky; width: 2.6rem; min-width: 2.6rem; max-width: 2.6rem; box-sizing: border-box;
                padding: 3px 2px; background: #151a24; z-index: 2; font-size: 0.78rem; }
table.hm .tot-r { left: 0; border-left: none; }
table.hm .tot-w { left: 2.6rem; box-shadow: 3px 0 4px rgba(0,0,0,0.35); }
table.hm th.atk, table.hm th.tot { z-index: 3; background: #1c2230; }
.c4 { background: #b3261e; color: #fff; font-weight: 700; } .c2 { background: #e3605a; color: #fff; }
.c1 { background: transparent; opacity: 0.45; } .ch { background: #3f8f5b; color: #fff; } .cq { background: #22704a; color: #fff; font-weight: 700; }
.c0 { background: #3c3f58; color: #fff; font-weight: 700; }
td.tot-w { color: #ff8a80; font-weight: 700; } td.tot-r { color: #81e6a1; font-weight: 700; }
th.tot-w { color: #ff8a80; } th.tot-r { color: #81e6a1; }

/* summary */
.summary { background: #1c2230; border: 1px solid #2c3446; border-radius: 12px; padding: 10px 14px; direction: rtl; line-height: 1.8; }
.ok { color: #81e6a1; font-weight: 700; } .bad { color: #ff8a80; font-weight: 700; }

/* tab 3: opponent blocks, counters, ranking, matchup matrix */
.opp-head { display: flex; gap: 10px; align-items: center; direction: rtl; }
.opp-head img { width: 64px; height: 64px; flex: 0 0 64px; image-rendering: pixelated; background: rgba(255,255,255,0.05); border-radius: 12px; }
.export-help { font-size: 0.85rem; opacity: 0.75; margin-bottom: 6px; line-height: 1.6; }
.threat-title { margin-top: 10px; font-size: 0.9rem; }
.mv-pct { opacity: 0.7; font-size: 0.8rem; }
.set-note { font-size: 0.8rem; opacity: 0.75; margin-top: 6px; }
.ctr-list { direction: rtl; display: flex; flex-direction: column; gap: 6px; margin-top: 4px; }
.ctr { display: flex; gap: 8px; align-items: flex-start; background: rgba(255,255,255,0.04); border-radius: 10px; padding: 5px 7px; }
.ctr img { width: 48px; height: 48px; flex: 0 0 48px; image-rendering: pixelated; }
.ctr-body { min-width: 0; }
.ctr-name { font-weight: 700; }
.ctr-why { font-size: 0.84rem; opacity: 0.9; line-height: 1.5; overflow-wrap: anywhere; }
.mu-chip { display: inline-block; border-radius: 999px; padding: 0 8px; font-size: 0.74rem; font-weight: 700; margin-inline-start: 4px; color: #fff; vertical-align: middle; }
.mu-counter { background: #1b6e42; } .mu-check { background: #6b8a1f; } .mu-bad { background: #8c2f2a; }
.seg { display: inline-block; }
.why-extra { background: rgba(130,220,160,0.10); }
table.rk { border-collapse: collapse; width: 100%; direction: rtl; font-size: 0.86rem; }
table.rk th, table.rk td { padding: 3px 6px; border-bottom: 1px solid #2a3142; text-align: center; white-space: nowrap; }
table.rk th { background: #1c2230; }
table.rk td.rk-name { text-align: right; }
table.rk td.rk-name img { width: 36px; height: 36px; vertical-align: middle; image-rendering: pixelated; margin-inline-end: 4px; }
table.hm.mx td { font-size: 0.86rem; min-width: 3.2rem; }
table.hm.mx td.mem { min-width: 4.6rem; }
table.hm.mx td.mem img { width: 40px; height: 40px; image-rendering: pixelated; display: block; margin: 0 auto; }
table.hm.mx td.mem .hm-name { font-size: 0.68rem; max-width: 74px; overflow: hidden; text-overflow: ellipsis; direction: ltr; margin: 0 auto; }
.mx-sep { opacity: 0.6; padding: 0 2px; }
td.mx-counter { background: #1b6e42; color: #fff; } td.mx-check { background: #6b8a1f; color: #fff; }
td.mx-bad { background: #8c2f2a; color: #fff; }
table.hm.mx td.tot-r { left: 0; }
.st-key-t3_opps [data-testid="stHorizontalBlock"] { flex-direction: row-reverse; }
.mx-legend { font-size: 0.82rem; opacity: 0.9; line-height: 1.9; }

/* strategy explanation */
.explain { background: #1c2230; border: 1px solid #2c3446; border-radius: 12px; padding: 10px 14px; line-height: 1.75; overflow-wrap: anywhere; }
.explain [dir="ltr"] { white-space: nowrap; }  /* never break inside a name like Rotom-Wash */
.ex-row + .ex-row { margin-top: 10px; }
.ex-title { font-weight: 700; }

/* Showdown export: Streamlit shows the st.code copy button only on hover, which a phone doesn't have.
   Keep it always visible, with a finger-sized (40px+) target. */
[data-testid="stCode"] > div:has([data-testid="stElementToolbarButton"]) { opacity: 1 !important; visibility: visible !important; }
[data-testid="stCode"] [data-testid="stElementToolbarButton"] { visibility: visible !important; }
[data-testid="stCode"] [data-testid="stElementToolbarButton"] button { min-width: 44px; min-height: 44px; display: inline-flex; align-items: center; justify-content: center; }

@media (max-width: 640px) {
  .block-container { padding-left: 0.6rem; padding-right: 0.6rem; }
  h1 { font-size: 1.7rem !important; }
  .moves { grid-template-columns: 1fr 1fr; }
}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def ltr(text: str) -> str:
    """Wrap an English name for display inside Hebrew text."""
    return f'<span dir="ltr">{html.escape(str(text))}</span>'


def type_badge(t: str) -> str:
    color = TYPE_COLORS.get(t, "#777")
    cls = "tbadge dark" if t in DARK_TEXT_TYPES else "tbadge"
    return f'<span class="{cls}" style="background:{color}">{html.escape(t)}</span>'
