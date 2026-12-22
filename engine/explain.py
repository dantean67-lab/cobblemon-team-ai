"""Strategy explanation, the pure part (Stage 3B): facts, vocabulary, validation and fallback text.

DATA DECIDES, AI EXPLAINS. The engine has already built the team. This module
  1. turns it into a small dict of computed facts (team_facts / opponent_facts), the only thing sent to the model,
  2. checks the model's Hebrew answer against those facts (validate) and removes what fails (repair),
  3. writes the same four fields from Hebrew templates when there is no usable answer (fallback).
No network and no Streamlit here: see engine/groq_client.py and engine/explain_service.py.

What the validation can and can't do: it checks every NAME (Pokémon, move, ability, item, nature, type),
who a move / ability / item is credited to, and every number written in digits. It can't check the reasoning
itself, or names the model writes in Hebrew letters (the prompt tells it to keep names in English).
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass

from . import moves as mv
from .data_loader import GameData
from .matchup import LABEL_ORDER, OpponentAnalysis
from .scoring import make_profile, pivot_member, team_summary
from .sets import ATTACKER_ROLES, PokemonSet, move_value
from .stats import NATURES

FIELDS = ("idea", "lead", "win", "watch_out")
SCHEMA = {
    "type": "object",
    "properties": {f: {"type": "string"} for f in FIELDS},
    "required": list(FIELDS),
    "additionalProperties": False,
}
ROLE_HE = {
    "phys_att": "תוקף פיזי", "spec_att": "תוקף מיוחד", "mixed_att": "תוקף משולב", "phys_wall": "חומה פיזית",
    "spec_wall": "חומה מיוחדת", "pivot": "Pivot", "hazard": "מניח מלכודות", "support": "תמיכה",
    "speed": "שליטה במהירות",
}
STYLE_HE = {"offense": "התקפה", "balance": "מאוזן", "stall": "סטול"}
RESULT = {"counter": "Counter", "check": "Check"}
MAX_ANSWERS = 2         # best team members listed per opponent
MAX_OPP_MOVES = 4       # moves listed per opponent (always the ones named in the matchups)


# ---------------------------------------------------------------------------------------------
# 1. Facts
# ---------------------------------------------------------------------------------------------

def _set_facts(data: GameData, s: PokemonSet) -> dict:
    out = {"name": data.species[s.form]["name"], "types": list(s.types)}
    if s.item:
        out["item"] = data.items[s.item]["name"]
    out["ability"] = data.abilities.get(s.ability, {}).get("name", s.ability)
    return out


def _tagged(data: GameData, s: PokemonSet, tag: str) -> str | None:
    return next((data.moves[m]["name"] for m in s.moves if tag in mv.move_tags(data, m)), None)


def _best_attack(data: GameData, s: PokemonSet) -> str | None:
    value = {m: move_value(data, m, s.types, s.bs, s.ability) for m in s.moves}
    best = min(value, key=lambda m: (-value[m], m), default=None)
    return data.moves[best]["name"] if best and value[best] > 0 else None


def team_facts(data: GameData, members: list[PokemonSet], style: str | None = None) -> dict:
    """Everything the model may know about a team (tabs 1 and 2)."""
    profiles = [make_profile(data, s) for s in members]
    name = {p.key: data.species[p.set.form]["name"] for p in profiles}
    summary = team_summary(data, profiles)
    team = []
    for s in members:
        f = _set_facts(data, s)
        f["role"] = ROLE_HE.get(s.role, s.role)
        f["nature"] = s.nature
        f["moves"] = [[data.moves[m]["name"], data.moves[m]["type"], data.moves[m]["category"]] for m in s.moves]
        team.append(f)
    facts: dict = {"team_size": len(members), "team": team}
    if style:
        facts["style"] = style
    facts["shared_weaknesses"] = [
        {"type": t, "weak": weak, "resist": res,
         "resisted_by": [name[p.key] for p in profiles if p.defense[data.types.index(t)] < 1]}
        for _, weak, t, res in summary["shared"]]
    facts["hits_hard"] = [t for t in data.types if t not in summary["uncovered"]]
    facts["no_strong_hit_on"] = summary["uncovered"]
    facts["speed_control"] = [name[p.key] for p in profiles if p.speed_control]
    piv = pivot_member(profiles, data)
    facts["pivot"] = name[piv.key] if piv else None

    # who opens: a trap setter, else a real pivot, else the fastest member
    setter = next((s for s in members if _tagged(data, s, "hazard")), None)
    if setter:
        facts["lead"] = {"name": name[setter.key()], "why": "sets_traps", "move": _tagged(data, setter, "hazard")}
    elif piv and piv.pivot:
        facts["lead"] = {"name": name[piv.key], "why": "pivot"}
    elif members:
        fast = min(members, key=lambda s: (-s.bs[5], s.key()))
        facts["lead"] = {"name": name[fast.key()], "why": "fastest"}
    # who wins: the attacker with a setup move first, then the highest attacking stat (a stall team may have none)
    hitters = [p for p in profiles if p.set.role in ATTACKER_ROLES and _best_attack(data, p.set)]
    if hitters:
        def rank(p):
            return (_tagged(data, p.set, "setup") is None, -p.attack, p.key)
        p = min(hitters, key=rank)
        facts["main_attacker"] = {"name": name[p.key], "move": _best_attack(data, p.set)}
        setup = _tagged(data, p.set, "setup")
        if setup:
            facts["main_attacker"]["setup_move"] = setup
    return facts


def opponent_facts(data: GameData, a: OpponentAnalysis) -> dict:
    """team_facts plus the opponents and the matchup results (tab 3). Kept short: the whole request should
    stay around 1,500 tokens, so matchup answers are lists (see SYSTEM_PROMPT for their order)."""
    facts = team_facts(data, a.team.members)
    del facts["hits_hard"]      # the matchups say this better

    def form(s: PokemonSet) -> str:
        return data.species[s.form]["name"]

    facts["opponents"], facts["matchups"] = [], []
    for j, (o, threats) in enumerate(zip(a.opponents, a.threats)):
        winners = sorted((r[j] for r in a.matrix if r[j].label in RESULT),
                         key=lambda m: (LABEL_ORDER[m.label], -m.score, m.cand.key()))[:MAX_ANSWERS]
        facts["matchups"].append({"vs": form(o), "answers": [
            [form(m.cand), RESULT[m.label], data.moves[m.mine.move]["name"], int(m.mine.hits),
             data.moves[m.switch_move]["name"] if m.switch_move else None] for m in winners]})
        named = {m.switch_move for m in winners}
        moves = sorted(threats, key=lambda mid: mid not in named)[:MAX_OPP_MOVES]
        f = {"name": form(o), "types": list(o.types), "ability": _set_facts(data, o)["ability"]}
        f["moves"] = [data.moves[mid]["name"] for mid in moves]
        facts["opponents"].append(f)
    wins = [sum(m.win for m in r) for r in a.matrix]
    if any(wins):
        best = min(range(len(wins)), key=lambda i: (-wins[i], -sum(m.score for m in a.matrix[i]), i))
        facts["lead"] = {"name": form(a.team.members[best]), "why": "beats_most", "beats": wins[best]}
    return facts


def facts_key(facts: dict) -> str:
    """The exact facts as compact JSON: what is sent to the model, and the cache key."""
    return json.dumps(facts, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------------------------------------
# 2. The request
# ---------------------------------------------------------------------------------------------

SYSTEM_PROMPT = """You explain a finished Pokémon team to a young player, in simple natural Hebrew.
The user message is JSON with every fact you may use. Write 4 fields, each 1-3 short sentences:
idea: the team's plan. lead: who to send first and why (use "lead"). win: how it wins (use "matchups" if given, else "main_attacker"). watch_out: what threatens it and how to answer.
Rules:
- Use only these facts. Never add a Pokémon, move, ability, item or type that is not in them.
- Credit a move, ability or item only to the Pokémon that has it, and name that Pokémon in the same sentence.
- Keep all those names in English exactly as given. Everything else is in Hebrew.
- Use no digits except numbers from the facts.
- Do not suggest replacing members or changing sets.
- Plain text: no Markdown, HTML, lists or emoji.
Meaning: moves = [name, type, category]; resisted_by = who can switch in; style offense=התקפה, balance=מאוזן, stall=סטול; answers = [member, result, its move, hits to KO, opponent's most dangerous move against it]; opponents and their moves are assumptions; Counter = switches in safely and wins; Check = wins one on one only; no answers = nobody beats it alone."""

MAX_PROBLEMS = 10


def build_messages(facts: dict, problems: list[str] | None = None) -> list[dict]:
    """problems: what was wrong with the first answer (the regeneration)."""
    user = facts_key(facts)
    if problems:
        shown = list(dict.fromkeys(problems))[:MAX_PROBLEMS]
        user += ("\nYour previous answer was rejected. Write all 4 fields again without these mistakes:\n- "
                 + "\n- ".join(shown))
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


# ---------------------------------------------------------------------------------------------
# 3. Vocabulary
# ---------------------------------------------------------------------------------------------

_CHARS = {ord(c): "-" for c in "‐‑‒–—―−"}                             # models love U-turn with U+2011
_CHARS |= {ord(c): "'" for c in "‘’ʼ′"} | {ord(c): '"' for c in "“”"}
_CHARS |= {ord(c): " " for c in "\u00a0\u2007\u2009\u202f\t"}
_CHARS |= {ord(c): None for c in "\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2060\u2066\u2067\u2068\u2069\ufeff"}


def normalize(text: str) -> str:
    """One spelling for dashes, quotes and spaces; no invisible direction marks."""
    return unicodedata.normalize("NFC", text).translate(_CHARS).replace("\r", "\n").strip()


def canon(name: str) -> str:
    """Lookup key: lowercase, no accents, dashes and spaces are the same ("U turn" = "U-turn")."""
    plain = unicodedata.normalize("NFD", normalize(name))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return re.sub(r"[\s\-]+", " ", plain).strip().lower()


@dataclass(frozen=True)
class Found:
    start: int
    end: int
    text: str
    name: str                       # canonical key
    kinds: frozenset[str]           # species / move / ability / item / nature / type / label


class Vocabulary:
    """Every name in data/processed, matched longest first."""

    def __init__(self, data: GameData):
        kinds: dict[str, set[str]] = {}
        spellings: dict[str, str] = {}

        def add(name: str, kind: str) -> None:
            key = canon(name)
            kinds.setdefault(key, set()).add(kind)
            spellings.setdefault(key, normalize(name))

        for sp in data.species.values():
            add(sp["name"], "species")
            add(sp["baseSpecies"], "species")
        for kind, table in (("move", data.moves), ("ability", data.abilities), ("item", data.items)):
            for x in table.values():
                add(x["name"], kind)
        for n in NATURES:
            add(n, "nature")
        for t in data.types:
            add(t, "type")
        self.kinds = {k: frozenset(v) for k, v in kinds.items()}
        # a Mega is the same Pokémon as its base form: {"charizard mega x": "charizard"}
        self.mega_base = {canon(sp["name"]): canon(data.species[sp["megaOf"]]["name"])
                          for sp in data.species.values() if sp.get("megaOf") in data.species}

        def pattern(name: str) -> str:
            words = [re.escape(w).replace("é", "[eé]") for w in re.split(r"[\s\-]+", name)]
            return r"[\s\-]+".join(words)

        names = sorted(spellings.values(), key=lambda n: (-len(n), n))
        # only Latin letters and digits block a match: Hebrew prefixes may touch a name ("ל-Garchomp", "וGarchomp")
        self._re = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(map(pattern, names)) + r")(?![A-Za-z0-9])", re.I)

    def find(self, text: str) -> list[Found]:
        out = []
        for m in self._re.finditer(text):
            key = canon(m.group())
            if m.group() == "rest":  # the ordinary word; the move is written "Rest"
                continue
            out.append(Found(m.start(), m.end(), m.group(), key, self.kinds[key]))
        return out


# ---------------------------------------------------------------------------------------------
# 4. Validation
# ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Problem:
    field: str
    sentence: int | None    # index in split_sentences(field); None = the whole field
    message: str            # English, sent to the model


# English words that are not names and may stay in the Hebrew text
GENERIC = frozenset("pivot check ko hp stab setup speed pokemon pokémon showdown cobblemon smogon ai ev evs "
                    "mega atk def spa spd spe".split())
LABELS = {"counter": "matchups", "stall": "style"}      # word -> what the facts must have for this meaning
OWNED = ("move", "ability", "item", "nature")
_MARKUP = re.compile(r"[<>`*#|{}\[\]_~]|&#?\w+;|https?:|^\s*[-•]\s")
_LATIN_WORD = re.compile(r"[A-Za-zÀ-ɏ][A-Za-zÀ-ɏ']*")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_ONE_ON_ONE = re.compile(r"\b1\s*(?:על|מול|נגד|v|vs)\s*1\b", re.I)
_END = re.compile(r"[.!?…]+[\"')]*|\n+")


class Allowed:
    """What the facts allow: every Pokémon with its own moves / ability / item, types and numbers."""

    def __init__(self, facts: dict, vocab: Vocabulary):
        self.facts = facts
        self.owned: dict[str, set[str]] = {}
        self.types: set[str] = set()
        self.words: set[str] = set()
        for mon in facts["team"] + facts.get("opponents", []):
            mine = {canon(m[0] if isinstance(m, list) else m) for m in mon["moves"]}
            mine |= {canon(mon[k]) for k in ("ability", "item", "nature") if mon.get(k)}
            name = canon(mon["name"])
            for alias in {name, vocab.mega_base.get(name, name)}:
                self.owned.setdefault(alias, set()).update(mine)
        self.numbers: set[float] = set()
        self._walk(facts, {k for k, v in vocab.kinds.items() if "type" in v})
        self.everything = set().union(*self.owned.values()) if self.owned else set()

    def _walk(self, x, type_names: set[str]) -> None:
        if isinstance(x, dict):
            for v in x.values():
                self._walk(v, type_names)
        elif isinstance(x, list):
            for v in x:
                self._walk(v, type_names)
        elif isinstance(x, (int, float)) and not isinstance(x, bool):
            self.numbers.add(float(x))
        elif isinstance(x, str):
            if canon(x) in type_names:
                self.types.add(canon(x))
            self.words.update(canon(x).split())

    def label_fits(self, word: str) -> bool:
        if word == "counter":
            return "matchups" in self.facts
        return word == "stall" and self.facts.get("style") == "stall"


def split_sentences(text: str, vocab: Vocabulary) -> list[str]:
    """Split on . ! ? and new lines, but never inside a name ("Mr. Mime") or a decimal number."""
    inside = [(f.start, f.end) for f in vocab.find(text)]
    out, last = [], 0
    for m in _END.finditer(text):
        i, j = m.span()
        if any(a <= i < b for a, b in inside) or (text[i - 1:i].isdigit() and text[j:j + 1].isdigit()):
            continue
        out.append(text[last:j])
        last = j
    out.append(text[last:])
    return [s.strip() for s in out if re.search(r"\w", s)]


def _hebrew_share(text: str) -> float:
    """Share of Hebrew letters, not counting the allowed English words (KO, Setup ...)."""
    text = _LATIN_WORD.sub(lambda m: "" if m.group().lower() in GENERIC else m.group(), text)
    letters = [c for c in text if c.isalpha()]
    return sum("א" <= c <= "ת" for c in letters) / len(letters) if letters else 0.0


def _without(text: str, found: list[Found]) -> str:
    for f in reversed(found):
        text = text[:f.start] + " " + text[f.end:]
    return text


def _name_problem(f: Found, mons: list[Found], ok: Allowed) -> str | None:
    if "species" in f.kinds and f.name in ok.owned:
        return None
    if "type" in f.kinds and f.name in ok.types:
        return None
    if f.name in LABELS and ok.label_fits(f.name):
        return None
    if f.kinds & set(OWNED):
        named = [m for m in mons if m.name in ok.owned]
        if any(f.name in ok.owned[m.name] for m in named):
            return None
        if f.name in ok.everything:
            if not named:
                return None
            return f'"{f.text}" does not belong to {" or ".join(dict.fromkeys(m.text for m in named))}'
    return f'"{f.text}" is not in the facts'


def sentence_problems(sentence: str, ok: Allowed, vocab: Vocabulary) -> list[str]:
    out = []
    if _MARKUP.search(sentence):
        out.append("no Markdown, HTML, lists or links")
    found = vocab.find(sentence)
    mons = [f for f in found if "species" in f.kinds]
    out += [p for f in found if (p := _name_problem(f, mons, ok))]
    rest = _without(sentence, found)
    for w in _LATIN_WORD.findall(rest):
        if not (w.islower() or w.lower() in GENERIC or canon(w) in ok.words):
            out.append(f'"{w}" is not a name from the facts')
    digits = _ONE_ON_ONE.sub(" ", rest) if "matchups" in ok.facts else rest
    for n in _NUMBER.findall(digits):
        if float(n.replace(",", ".")) not in ok.numbers:
            out.append(f"the number {n} is not in the facts")
    if any(c.isnumeric() and not c.isdecimal() for c in rest):
        out.append("write no fractions or special number signs")
    if any(c.isalpha() and not ("א" <= c <= "ת" or _LATIN_WORD.match(c)) for c in rest):
        out.append("use only Hebrew, and English for names")
    elif _hebrew_share(rest) < 0.5:
        out.append("the sentence is not in Hebrew")
    return out


def parse_answer(text: str) -> dict[str, str]:
    """The model's JSON -> the string fields it really has ({} when it isn't a JSON object)."""
    try:
        raw = json.loads(text)
    except (TypeError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {f: normalize(raw[f]) for f in FIELDS if isinstance(raw.get(f), str)}


def _field_problem(text: str, vocab: Vocabulary) -> str | None:
    """Checks on a whole field (also run on what is left after removing bad sentences)."""
    if not text.strip():
        return "the field is empty"
    if _hebrew_share(_without(text, vocab.find(text))) < 0.6:
        return "the text must be mostly Hebrew"
    return None


def validate(answer: dict[str, str], facts: dict, vocab: Vocabulary) -> list[Problem]:
    """Every problem in the answer; an empty list means it may be shown."""
    if not answer:
        return [Problem(f, None, "the answer must be JSON with the 4 text fields idea, lead, win, watch_out")
                for f in FIELDS]
    ok = Allowed(facts, vocab)
    out = []
    for f in FIELDS:
        text = answer.get(f, "")
        whole = _field_problem(text, vocab)
        if whole:
            out.append(Problem(f, None, f"{f}: {whole}"))
        for i, s in enumerate(split_sentences(text, vocab)):
            out += [Problem(f, i, f"{f}: {p}") for p in dict.fromkeys(sentence_problems(s, ok, vocab))]
    return out


# ---------------------------------------------------------------------------------------------
# 5. The result: AI text, repaired AI text, or the automatic text
# ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Explanation:
    fields: dict[str, str]
    ai_fields: tuple[str, ...] = ()       # the fields written by the model (validated)
    reason: str | None = None             # why there is automatic text (see ui/explain_view.py)
    retry_after: float | None = None      # seconds, after a 429


def repair(answer: dict[str, str], problems: list[Problem], facts: dict, vocab: Vocabulary) -> Explanation:
    """Remove the bad sentences; a field with nothing left gets the automatic text."""
    auto = fallback_fields(facts)
    fields, ai = {}, []
    for f in FIELDS:
        mine = [p for p in problems if p.field == f]
        bad = {p.sentence for p in mine if p.sentence is not None}
        sentences = split_sentences(answer.get(f, ""), vocab)
        text = " ".join(s for i, s in enumerate(sentences) if i not in bad)
        if _field_problem(text, vocab):
            fields[f] = auto[f]
        else:
            fields[f] = text
            ai.append(f)
    return Explanation(fields, tuple(ai), None if len(ai) == len(FIELDS) else "invalid")


def fallback(facts: dict, reason: str, retry_after: float | None = None) -> Explanation:
    return Explanation(fallback_fields(facts), (), reason, retry_after)


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " ו-" + names[-1]


def fallback_fields(facts: dict) -> dict[str, str]:
    """The four fields from Hebrew templates. They pass validate() themselves (tested)."""
    team, matchups = facts["team"], facts.get("matchups")
    attackers = [m["name"] for m in team if m["role"] in {ROLE_HE[r] for r in ATTACKER_ROLES}]
    others = [m["name"] for m in team if m["name"] not in attackers]

    # idea
    idea = []
    if matchups:
        idea.append("הקבוצה נבנתה במיוחד נגד היריב הזה.")
    elif facts.get("style"):
        idea.append(f"זו קבוצה בסגנון {STYLE_HE[facts['style']]}.")
    if attackers:
        idea.append(f"מי שתוקף: {_join(attackers)}.")
    if others:
        idea.append(f"מי שמגן ותומך: {_join(others)}.")

    # lead
    ld = facts.get("lead")
    lead = "אפשר לפתוח עם כל אחד מהקבוצה."
    if ld:
        why = {"sets_traps": f"הוא מניח מלכודות עם {ld.get('move')}, והן פוגעות בכל פוקימון שהיריב מכניס",
               "pivot": "הוא עמיד, ונוח להחליף ממנו לפוקימון אחר",
               "fastest": "הוא המהיר ביותר בקבוצה",
               "beats_most": "הוא מנצח הכי הרבה פוקימונים של היריב אחד על אחד"}[ld["why"]]
        lead = f"כדאי לפתוח עם {ld['name']}: {why}."

    # win
    beats: dict[tuple, list[str]] = {}      # (member, move) -> the opponents it is the best answer to
    for m in matchups or []:
        if m["answers"]:
            beats.setdefault((m["answers"][0][0], m["answers"][0][2]), []).append(m["vs"])
    main = facts.get("main_attacker")
    if beats:
        best = sorted(beats.items(), key=lambda kv: -len(kv[1]))[:3]
        win = " ".join(f"נגד {_join(vs)} שולחים את {name} עם {move}." for (name, move), vs in best)
    elif main:
        win = f"התוקף המרכזי הוא {main['name']}: "
        win += f"הוא מתחזק עם {main['setup_move']} ואז תוקף עם {main['move']}." if main.get("setup_move") \
            else f"הוא תוקף עם {main['move']}."
    else:
        win = "הקבוצה מנצחת לאט: היא מחזיקה מעמד ומתישה את היריב."

    # watch_out
    watch = []
    unbeaten = [m["vs"] for m in matchups or [] if not m["answers"]]
    if unbeaten:
        watch.append(f"נגד {_join(unbeaten)} אין בקבוצה מי שמנצח לבד, אז צריך לשלב שני פוקימונים.")
    if facts["shared_weaknesses"]:
        w = facts["shared_weaknesses"][0]
        s = f"החולשה הגדולה של הקבוצה היא מהלכי {w['type']} (חלשים: {w['weak']}, עמידים: {w['resist']})."
        if w["resisted_by"]:
            s += f" מול מהלך כזה כדאי להכניס את {' או את '.join(w['resisted_by'][:2])}."
        watch.append(s)
    else:
        watch.append("אין לקבוצה חולשה משותפת גדולה.")
    if facts["no_strong_hit_on"] and not unbeaten:
        watch.append(f"אף אחד בקבוצה לא פוגע חזק ב-{_join(facts['no_strong_hit_on'][:3])}.")
    if not facts["speed_control"]:
        watch.append("אין בקבוצה פוקימון מהיר, אז היריב יתקוף בדרך כלל ראשון.")
    out = {"idea": " ".join(idea), "lead": lead, "win": win, "watch_out": " ".join(watch[:3])}
    return {f: normalize(t) for f, t in out.items()}


def segments(text: str, vocab: Vocabulary) -> list[tuple[str, bool]]:
    """Split text into (part, is_english) so the UI can wrap English names left-to-right."""
    spans = [(f.start, f.end) for f in vocab.find(text)]
    for m in _LATIN_WORD.finditer(text):
        if not any(a <= m.start() < b for a, b in spans):
            spans.append(m.span())
    out, last = [], 0
    for a, b in sorted(spans):
        if a > last:
            out.append((text[last:a], False))
        out.append((text[a:b], True))
        last = b
    if last < len(text):
        out.append((text[last:], False))
    return out


__all__ = ["team_facts", "opponent_facts", "facts_key", "build_messages", "Vocabulary", "validate", "parse_answer",
           "repair", "fallback", "fallback_fields", "segments", "Explanation", "FIELDS", "SCHEMA", "ROLE_HE"]
