"""Tab 3 ("נגד יריב") HTML: opponent header, assumed set, counters, ranking and the matchup matrix."""
from __future__ import annotations

import html
import math

from engine.data_loader import GameData
from engine.matchup import Matchup, explain_parts_he
from engine.sets import PokemonSet

from .cards import evs_text
from .rtl_css import TYPE_COLORS, ltr, type_badge
from .sprites import img_tag

LABEL_HE = {"counter": "Counter", "check": "Check", "bad": "בעייתי"}
LABEL_HELP = {
    "counter": "נכנס בבטחה (מקבל פחות מ-35% גם מהמהלך הכי חזק של היריב) ומנצח",
    "check": "מנצח 1 על 1, אבל לא נכנס בבטחה",
    "bad": "מפסיד",
}


def label_chip(label: str) -> str:
    text = ltr(LABEL_HE[label]) if label != "bad" else LABEL_HE[label]
    return f'<span class="mu-chip mu-{label}" title="{LABEL_HELP[label]}">{text}</span>'


def opp_head_html(data: GameData, s: PokemonSet) -> str:
    badges = "".join(type_badge(t) for t in s.types)
    return (f'<div class="opp-head">{img_tag(data.species[s.form], s.name)}<div>'
            f'<div class="pc-name">{ltr(s.name)}</div><div class="badge-row">{badges}</div></div></div>')


def assumed_set_html(data: GameData, s: PokemonSet) -> str:
    item = data.items[s.item]["name"] if s.item else "—"
    ability = data.abilities.get(s.ability, {}).get("name", s.ability)
    moves = "".join(
        f'<div class="move" style="border-left-color:{TYPE_COLORS.get(data.moves[m]["type"], "#888")}">'
        f'{html.escape(data.moves[m]["name"])}</div>' for m in s.moves)
    return (f'<div class="pc-rows rtl"><b>פריט:</b> {ltr(item)} · <b>יכולת:</b> {ltr(ability)}<br>'
            f'<b>טבע:</b> {ltr(s.nature)} · <b>{ltr("EVs")}:</b> {ltr(evs_text(s.evs))}</div>'
            f'<div class="moves">{moves}</div>'
            '<div class="rtl set-note">⚠️ זה הסט שהמנוע בונה לפוקימון הזה בהגדרות הנוכחיות. '
            'הסט האמיתי של היריב יכול להיות שונה.</div>')


def threats_html(data: GameData, s: PokemonSet, moves: tuple[str, ...] | list[str]) -> str:
    """The opponent's threat pool (engine/threats.py) with each move's Smogon usage % when known."""
    usage = data.usage.get(s.species, {}).get("moves", {})
    in_set = set(s.moves)
    items = []
    for m in moves:
        pct = usage.get(m)
        tail = f" · {round(pct * 100)}%" if pct is not None else ""
        items.append(f'<div class="move" style="border-left-color:{TYPE_COLORS.get(data.moves[m]["type"], "#888")}">'
                     f'{html.escape(data.moves[m]["name"])}<span class="mv-pct">{tail}</span></div>')
    extra = [m for m in moves if m not in in_set]
    if not usage and extra:
        foot = "אין נתוני שימוש לפוקימון הזה, אז נוספו מהלך STAB ומהלך כיסוי שהוא יכול ללמוד."
    elif not usage:
        foot = "אין נתוני שימוש לפוקימון הזה."
    else:
        foot = f"מהסט, ועוד כל מהלך תוקף עם לפחות 10% שימוש ב-{ltr('Smogon')} שהוא יכול ללמוד בקובלמון."
    return ('<div class="rtl threat-title"><b>מהלכים נפוצים שנלקחו בחשבון</b></div>'
            f'<div class="moves">{"".join(items)}</div>'
            f'<div class="rtl set-note">{foot} המנוע מניח שהיריב משתמש במהלך הכי מסוכן מהרשימה נגד כל פוקימון.</div>')


def _why(data: GameData, m: Matchup) -> str:
    """Explanation segments that never break inside (a line wraps only between the "·" separators)."""
    return " · ".join(f'<span class="seg">{p}</span>' for p in explain_parts_he(data, m, ltr))


def counters_html(data: GameData, counters: list[Matchup]) -> str:
    if not counters:
        return '<div class="rtl">אין מועמדים.</div>'
    rows = []
    for m in counters:
        c = m.cand
        rows.append(f'<div class="ctr">{img_tag(data.species[c.form], c.name)}<div class="ctr-body">'
                    f'<div class="ctr-name">{ltr(c.name)} {label_chip(m.label)}</div>'
                    f'<div class="ctr-why">{_why(data, m)}</div></div></div>')
    return '<div class="ctr-list">' + "".join(rows) + "</div>"


def ranking_html(data: GameData, ranking, n_opp: int) -> str:
    rows = []
    for i, (s, total, wins, counters) in enumerate(ranking, 1):
        rows.append(f'<tr><td>{i}</td><td class="rk-name">{img_tag(data.species[s.form], s.name)}'
                    f'<span dir="ltr">{html.escape(s.name)}</span></td><td>{total:.1f}</td>'
                    f'<td>{wins}/{n_opp}</td><td>{counters}</td></tr>')
    return ('<div class="hm-wrap"><table class="rk"><thead><tr><th>#</th><th>פוקימון</th><th>ציון</th>'
            '<th>מנצח</th><th>Counter</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>")


def _hits(n: float) -> str:
    return "∞" if n == math.inf else str(int(n))


def matrix_html(data: GameData, matrix: list[list[Matchup]], opponents: list[PokemonSet]) -> str:
    """Team members (rows) x opponent members (columns). The member column sticks to the right edge
    (RTL start), so on a phone only the opponent columns scroll sideways."""
    head = "".join(f'<th>{img_tag(data.species[o.form], o.name)}<div class="hm-name">{html.escape(o.name)}</div></th>'
                   for o in opponents)
    body = []
    for row in matrix:
        me = row[0].cand
        cells = "".join(
            f'<td class="mx-{m.label}" title="{html.escape(LABEL_HE[m.label])}">'
            f'<b><bdi>{_hits(m.mine.hits)}</bdi></b><span class="mx-sep">/</span><bdi>{_hits(m.theirs.hits)}</bdi></td>'
            for m in row)
        wins = sum(m.win for m in row)
        body.append(f'<tr><td class="atk mem">{img_tag(data.species[me.form], me.name)}'
                    f'<div class="hm-name">{html.escape(me.name)}</div></td>{cells}'
                    f'<td class="tot tot-r">{wins}</td></tr>')
    return (f'<div class="hm-wrap"><table class="hm mx"><thead><tr><th class="atk">הקבוצה שלך</th>{head}'
            f'<th class="tot tot-r">מנצח</th></tr></thead><tbody>{"".join(body)}</tbody></table></div>')


MATRIX_LEGEND = (
    '<div class="rtl mx-legend">בכל משבצת: <b>כמה מכות החבר צריך</b> כדי להפיל את היריב / כמה מכות היריב צריך '
    'כדי להפיל אותו (∞ = לא יכול). '
    '<span class="mu-chip mu-counter"><span dir="ltr">Counter</span></span> נכנס בבטחה ומנצח · '
    '<span class="mu-chip mu-check"><span dir="ltr">Check</span></span> מנצח 1 על 1 · '
    '<span class="mu-chip mu-bad">בעייתי</span> מפסיד</div>'
)


def wins_line(row: list[Matchup]) -> str:
    """Card extra line: which opponent members this team member beats."""
    beats = [m for m in row if m.win]
    if not beats:
        return "🛡️ לא מנצח אף אחד מהיריבים 1 על 1 (תורם להגנה ולכיסוי)"
    names = ", ".join('<span class="seg">' + ltr(m.opp.name) + (f" ({ltr('Counter')})" if m.label == "counter" else "")
                      + "</span>" for m in beats)
    return f"⚔️ מנצח את: {names}"
