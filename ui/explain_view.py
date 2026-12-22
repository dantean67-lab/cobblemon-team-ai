"""The strategy explanation box under every team. The app writes the text itself (engine/explain.fallback_fields).
The AI text and its "✨ הסבר אסטרטגיה" button are switched off: see AI_EXPLANATION."""
from __future__ import annotations

import html
import math

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from engine.data_loader import GameData
from engine.explain import FIELDS, Explanation, Vocabulary, facts_key, fallback_fields, segments
from engine.explain_service import ExplainService
from engine.groq_client import ask_groq

from .rtl_css import ltr

# False: the automatic text, shown at once; no button, no key, nothing is sent to Groq.
# True: the button that asks Groq. Off since 2026-12-22: validate() checks names, not claims, and all 5 live
# answers that were tried had wrong claims or broken Hebrew.
AI_EXPLANATION = False

BUTTON = "✨ הסבר אסטרטגיה"
TITLE_HE = {"idea": "💡 הרעיון של הקבוצה", "lead": "🚀 עם מי פותחים", "win": "🏆 איך מנצחים",
            "watch_out": "⚠️ ממה להיזהר"}
AI_CAPTION = "נכתב על ידי AI ונבדק מול נתוני הקבוצה"
AUTO_CAPTION = "הסבר אוטומטי, בלי AI"
REASON_HE = {
    "no_key": "עוד לא הוגדר מפתח ל-AI באתר",
    "timeout": "ה-AI לא ענה בזמן, אפשר לנסות שוב",
    "network": "אין כרגע חיבור ל-AI, אפשר לנסות שוב",
    "http": "יש כרגע תקלה ב-AI, אפשר לנסות שוב מאוחר יותר",
    "auth": "המפתח של ה-AI לא התקבל",
    "daily": "נגמרו הסברי ה-AI של האתר להיום, אפשר לנסות שוב מחר",
    "invalid": "התשובה של ה-AI לא עברה את הבדיקה, אפשר לנסות שוב",
}


@st.cache_resource(show_spinner=False)
def get_service(_data: GameData) -> ExplainService:
    """One per server process: the cache and the daily count are shared by all users."""
    return ExplainService(Vocabulary(_data), ask_groq)


def _api_key() -> str | None:
    try:
        return str(st.secrets["GROQ_API_KEY"]).strip() or None
    except (StreamlitSecretNotFoundError, KeyError):  # no secrets file / no such secret
        return None


def _wait_he(seconds: float | None) -> str:
    if seconds is None:
        return "אפשר לנסות שוב בעוד כמה דקות"
    if seconds <= 90:
        return f"אפשר לנסות שוב בעוד {max(1, math.ceil(seconds))} שניות"
    if seconds <= 90 * 60:
        return f"אפשר לנסות שוב בעוד {math.ceil(seconds / 60)} דקות"
    return f"אפשר לנסות שוב בעוד {math.ceil(seconds / 3600)} שעות"


def caption_he(exp: Explanation) -> str:
    if len(exp.ai_fields) == len(FIELDS):
        return AI_CAPTION
    if exp.ai_fields:
        parts = ", ".join(f'"{TITLE_HE[f].split(" ", 1)[1]}"' for f in FIELDS if f not in exp.ai_fields)
        return f"{AI_CAPTION}. {parts}: {AUTO_CAPTION}, כי מה שה-AI כתב שם לא עבר את הבדיקה"
    reason = (f"יותר מדי בקשות ל-AI כרגע, {_wait_he(exp.retry_after)}" if exp.reason == "rate_limit"
              else REASON_HE.get(exp.reason, REASON_HE["http"]))
    return f"{AUTO_CAPTION} ({reason})"


def explanation_html(exp: Explanation, vocab: Vocabulary) -> str:
    """Escapes everything; English names go through the LTR helper (which escapes too). New lines are kept."""
    rows = []
    for f in FIELDS:
        text = "".join(ltr(part) if english else html.escape(part).replace("\n", "<br>")
                       for part, english in segments(exp.fields[f], vocab))
        rows.append(f'<div class="ex-row"><div class="ex-title">{TITLE_HE[f]}</div><div>{text}</div></div>')
    return f'<div class="explain rtl">{"".join(rows)}</div>'


def render_explanation(data: GameData, tab: str, facts: dict) -> None:
    """tab: a short unique name for the widget keys. Nothing is ever sent to Groq without a press."""
    st.subheader("הסבר אסטרטגיה")
    if not AI_EXPLANATION:
        st.markdown(explanation_html(Explanation(fallback_fields(facts)), get_service(data).vocab),
                    unsafe_allow_html=True)
        return
    state_key, team = f"explain_{tab}", facts_key(facts)
    if st.button(BUTTON, key=f"explain_btn_{tab}", use_container_width=True):
        with st.spinner("כותב הסבר…"):
            st.session_state[state_key] = (team, get_service(data).explain(facts, _api_key()))
    saved = st.session_state.get(state_key)
    if saved and saved[0] == team:  # an explanation of an older team is not shown
        st.markdown(explanation_html(saved[1], get_service(data).vocab), unsafe_allow_html=True)
        st.caption(caption_he(saved[1]))
    else:
        st.caption("לחיצה על הכפתור שולחת את נתוני הקבוצה ל-AI, והוא מסביר איך לשחק איתה.")
