"""The finished Hebrew explanation, read back and checked claim by claim against the engine.

check() parses the text with the exact sentence templates (anything else is an error) and recomputes every
claim from the sets, the damage code and the matchup matrix. It never looks at the facts dict. The second half
plants wrong names, moves and numbers, and old bugs, and proves that check() catches them."""
import random
import re
from dataclasses import dataclass

import pytest

from engine import explain
from engine import moves as mv
from engine.damage import causes_indirect_damage, fighter, speed
from engine.explain import FIELDS, fallback_fields, normalize, opponent_facts, team_facts
from engine.legality import opponent_species
from engine.matchup import COUNTER_MAX_PCT, analyze, matchup, opponent_sets, opponent_threats
from engine.scoring import attack_stat, make_profile
from engine.search import build_team
from engine.sets import ATTACKER_ROLES, BULKY_SUM, bulk, move_value
from engine.types import defensive_multiplier, effectiveness

N_TEAMS, N_OPPONENTS = 100, 20
FLYERS = "חוץ ממי שמעופף או מרחף"
TRAPS = {       # sideCondition in the move data -> what the text must say
    "stealthrock": "הוא מניח את המלכודת {}, וכמעט כל פוקימון שהיריב מכניס נפגע ממנה.",
    "spikes": "הוא מניח את המלכודת {}, והיא פוגעת במי שהיריב מכניס, " + FLYERS + ".",
    "toxicspikes": "הוא מניח את המלכודת {}, והיא יכולה להרעיל את מי שהיריב מכניס.",
    "stickyweb": "הוא מניח את המלכודת {}, והיא מאטה את מי שהיריב מכניס, " + FLYERS + ".",
}
STYLES = {"offense": "זו קבוצה בסגנון התקפה: היא מנסה לנצח מהר.", "balance": "זו קבוצה בסגנון מאוזן.",
          "stall": "זו קבוצה בסגנון סטול: היא מגינה ומתישה את היריב לאט."}


@dataclass
class Case:
    members: list
    level: int
    style: str | None = None
    analysis: object = None

    def text(self, data):
        facts = (opponent_facts(data, self.analysis, self.level) if self.analysis
                 else team_facts(data, self.members, self.level, self.style))
        return fallback_fields(facts)


class Reader:
    """Takes known sentences off the front of a field, one after the other."""

    def __init__(self, text, slots):
        self.rest, self.slots = text, slots

    def take(self, template):
        """The {slot} values when the text starts with this sentence, else None."""
        pattern = "".join(f"(?P<{p[1:-1]}>{self.slots[p[1:-1].rstrip('0123456789')]})" if p[:1] == "{" else re.escape(p)
                          for p in re.split(r"(\{\w+\})", template))
        m = re.match(pattern + r"(?: |\n|$)", self.rest)
        if not m:
            return None
        self.rest = self.rest[m.end():]
        return m.groupdict()


def one_of(names):
    return "(?:" + "|".join(re.escape(n) for n in sorted(names, key=lambda n: (-len(n), n))) + ")"


def many(names):
    x = one_of(names)
    return f"{x}(?:(?:, {x})* ו-{x})?"


def listed(text):
    return re.split(r", | ו-", text) if text else []


def check(data, case, text) -> list[str]:
    """Every false, missing or unknown claim in the text."""
    bad, a = [], case.analysis

    def expect(got, want, what):
        if got != want:
            bad.append(f"{what}: the text says {got}, the engine says {want}")

    def nm(s):
        return normalize(data.species[s.form]["name"])      # the text writes Farfetch'd with a plain '

    def tagged(s, tag):
        return [data.moves[m]["name"] for m in s.moves if tag in mv.move_tags(data, m)]

    team = {nm(s): s for s in case.members}
    assert len(team) == len(case.members)
    opps = [nm(o) for o in a.opponents] if a else ["-"]
    move = one_of(m["name"] for m in data.moves.values())
    slots = {"name": one_of(team), "names": many(team), "opps": many(opps), "move": move, "setup": move, "n": r"\d+",
             "type": one_of(data.types), "types": many(data.types),
             "either": f"{one_of(team)}(?: או את {one_of(team)})?"}
    read = {f: Reader(text[f], slots) for f in FIELDS}

    # ---- idea
    r = read["idea"]
    if a:
        expect(r.take("הקבוצה נבנתה במיוחד נגד היריב הזה.") is not None, True, "built against this opponent")
    elif case.style:
        expect(r.take(STYLES[case.style]) is not None, True, f"style {case.style}")
    for sentence, attacks in (("מי שתוקף: {names}.", True), ("מי שמגן ותומך: {names}.", False)):
        got = r.take(sentence)
        expect(listed(got and got["names"]), [n for n, s in team.items() if (s.role in ATTACKER_ROLES) == attacks],
               sentence)

    # ---- lead
    r = read["lead"]
    speeds = {n: speed(fighter(data, s, case.level)) for n, s in team.items()}
    trappers = [n for n, s in team.items() if tagged(s, "hazard")]
    resists = {n: sum(defensive_multiplier(data, t, s.types, s.ability) < 1 for t in data.types)
               for n, s in team.items()}
    pivots = [n for n, s in team.items()
              if bulk(s.bs) >= BULKY_SUM and (tagged(s, "pivot") or s.ability == "regenerator")]
    wins = {nm(row[0].cand): sum(m.win for m in row) for row in a.matrix} if a else {}
    got = r.take("כדאי לפתוח עם {name}:")
    lead = got and got["name"]
    if lead is None:
        bad.append("no lead")
    elif any(wins.values()):
        total = {nm(row[0].cand): sum(m.score for m in row) for row in a.matrix}
        expect(lead, max(team, key=lambda n: (wins[n], total[n])), "beats the most opponents")
        said = None
        if r.take("הוא מנצח אחד על אחד את כל הפוקימונים של היריב.") is not None:
            said = (len(opps), len(opps))
        elif got := r.take("הוא מנצח אחד על אחד {n1} מתוך {n2} הפוקימונים של היריב."):
            said = (int(got["n1"]), int(got["n2"]))
            expect(said[0] < said[1], True, "a number only when it does not beat all")
        expect(said, (wins[lead], len(opps)), "opponents the lead beats")
    elif trappers:
        expect(lead, trappers[0], "sets a trap")
        trap = next(m for m in team[trappers[0]].moves if "hazard" in mv.move_tags(data, m))
        m = data.moves[trap]
        expect(causes_indirect_damage(m), m["sideCondition"] != "stickyweb", "which traps hurt")
        expect(r.take(TRAPS[m["sideCondition"]].format(m["name"])) is not None, True, f"what {m['name']} does")
    elif pivots:
        expect(lead, min(pivots, key=lambda n: (-resists[n], -bulk(team[n].bs), team[n].species)), "pivot")
        got = r.take("הוא עמיד, ועם {move} הוא יוצא ומכניס במקומו את מי שמתאים.")
        if got is None and r.take("הוא עמיד, ונוח להחליף ממנו לפוקימון אחר.") is not None:
            got = {"move": None}
        expect(got["move"] if got else "nothing", next(iter(tagged(team[lead], "pivot")), None), "the lead's switching move")
    else:
        expect(lead, min(team, key=lambda n: (-speeds[n], team[n].key())), f"fastest of {speeds}")
        expect(r.take("הוא המהיר ביותר בקבוצה.") is not None, True, "fastest")

    # ---- win
    r = read["win"]
    cells = {}          # opponent -> {member: matchup}, computed again from the sets
    if a:
        for o, threats, name in zip(a.opponents, a.threats, opps):
            cells[name] = {n: matchup(data, s, o, case.level, threats) for n, s in team.items()}
            for n, m in cells[name].items():
                label = ("counter" if m.win_after_switch and m.switch_pct < COUNTER_MAX_PCT else
                         "check" if m.win else "bad")
                shown = next(x for row in a.matrix for x in row if nm(x.cand) == n and x.opp is o)
                expect((m.label, shown.label), (label, label), f"label of {n} against {name}")
    beaten = {o: [n for n, m in col.items() if m.label != "bad"] for o, col in cells.items()}
    counters = {o: [n for n, m in col.items() if m.label == "counter"] for o, col in cells.items()}

    def best_move(s):
        value = {m: move_value(data, m, s.types, s.bs, s.ability) for m in s.moves}
        top = min(value, key=lambda m: (-value[m], m))
        return data.moves[top]["name"] if value[top] > 0 else None

    hitters = [s for s in case.members if s.role in ATTACKER_ROLES and best_move(s)]
    hitters.sort(key=lambda s: (-attack_stat(data, s) * (1.5 if tagged(s, "setup") else 1), s.key()))
    order = [(nm(s), next(iter(tagged(s, "setup")), None), best_move(s)) for s in hitters]

    def attacker(plain, with_setup):
        got = r.take(with_setup) or r.take(plain)
        return got and (got["name"], got.get("setup"), got["move"])

    if any(beaten.values()):
        said = {}
        for line in r.rest.split("\n"):         # one sentence on each line
            one = Reader(line, slots)
            got = one.take("נגד {opps} שולחים את {name} עם {move}.")
            if got is None or one.rest:
                bad.append(f"unknown line: {line}")
                continue
            for o in listed(got["opps"]):
                expect(o in said, False, f"{o} is listed twice")
                said[o] = (got["name"], got["move"])
        r.rest = ""
        want = {}
        for o, names in beaten.items():
            if names:
                top = min(names, key=lambda n: (n not in counters[o], -cells[o][n].score, team[n].key()))
                want[o] = (top, data.moves[cells[o][top].mine.move]["name"])
                assert cells[o][top].mine.move in team[top].moves
        expect(said, want, "who to send against whom")
    elif order:
        expect(attacker("התוקף המרכזי הוא {name}: הוא תוקף עם {move}.",
                        "התוקף המרכזי הוא {name}: הוא מתחזק עם {setup} ואז תוקף עם {move}."), order[0], "main attacker")
        expect(attacker("אם הוא נופל, ממשיכים עם {name}, שתוקף עם {move}.",
                        "אם הוא נופל, ממשיכים עם {name}, שמתחזק עם {setup} ואז תוקף עם {move}."),
               order[1] if len(order) > 1 and not a else None, "second attacker")
    else:
        expect(r.take("הקבוצה מנצחת לאט: היא מחזיקה מעמד ומתישה את היריב.") is not None, True, "no attacker")

    # ---- watch out
    r = read["watch_out"]
    got = r.take("נגד {opps} אין בקבוצה מי שמנצח לבד, אז צריך לשלב שני פוקימונים.")
    expect(listed(got and got["opps"]), [o for o, names in beaten.items() if not names], "nobody beats")
    said = []
    while got := r.take("רק {name} מנצח את {opps}, אז חשוב לשמור עליו."):
        said += [(o, got["name"]) for o in listed(got["opps"])]
    expect(sorted(said), sorted((o, names[0]) for o, names in beaten.items() if len(names) == 1), "only one beats")
    got = r.take("מול {opps} אין בקבוצה מי שגם נכנס בבטחה וגם מנצח, אז מכניסים את מי שמנצח רק אחרי שפוקימון שלכם נפל.")
    expect(listed(got and got["opps"]), [o for o, names in beaten.items() if names and not counters[o]],
           "a Check but no Counter")
    mult = {t: [defensive_multiplier(data, t, s.types, s.ability) for s in team.values()] for t in data.types}
    shared = [(sum(x > 1 for x in xs), sum(x < 1 for x in xs), t) for t, xs in mult.items()]
    shared = sorted((x for x in shared if x[0] >= 2 and x[0] > x[1]), key=lambda x: (x[1] - x[0], -x[0], x[2]))
    got = r.take("החולשה הגדולה של הקבוצה היא מהלכי {type} (חלשים: {n1}, עמידים: {n2}).")
    expect(got and (int(got["n1"]), int(got["n2"]), got["type"]), shared[0] if shared else None, "biggest weakness")
    got = r.take("מול מהלך כזה כדאי להכניס את {either}.")
    expect(got["either"].split(" או את ") if got else [],
           [n for n, x in zip(team, mult[shared[0][2]]) if x < 1][:2] if shared else [], "who resists it")
    calm = r.take("אין לקבוצה חולשה משותפת גדולה.") is not None
    hit = {data.moves[m]["type"] for s in case.members for m in s.moves if mv.is_damaging(data.moves[m])}
    got = r.take("אף אחד בקבוצה לא פוגע חזק בפוקימונים מסוג {types}.")
    expect(listed(got and got["types"]),
           [] if a else [t for t in data.types if not any(effectiveness(data, h, [t]) > 1 for h in hit)],
           "types nobody hits hard")
    slow = r.take("אין בקבוצה פוקימון מהיר, אז היריב יתקוף בדרך כלל ראשון.") is not None
    expect(slow, not any(make_profile(data, s).speed_control for s in case.members), "nobody is fast")
    if a:
        alone = text["watch_out"] == "אין לקבוצה חולשה משותפת גדולה."
        needed = not shared and not slow and all(counters[o] and len(beaten[o]) > 1 for o in beaten)
        expect((calm, alone), (needed, needed), "no shared weakness, only when there is nothing else to say")
    else:
        expect(calm, not shared, "no shared weakness")

    bad += [f"{f}: unknown text: {r.rest}" for f, r in read.items() if r.rest]
    return bad


def pick(rnd, candidates, n):
    """n random sets, one per species."""
    out = {}
    for s in rnd.sample(candidates, min(len(candidates), 4 * n)):
        out.setdefault(s.species, s)
    return list(out.values())[:n]


@pytest.fixture(scope="module")
def cases(data, default_settings, default_candidates, all_on_settings, all_on_candidates):
    """100 teams (half built by the engine, half completely random) and 20 opponents. Fixed seeds."""
    out, sources = [], ((default_settings, default_candidates), (all_on_settings, all_on_candidates))
    for i in range(N_TEAMS):
        rnd = random.Random(1000 + i)
        pool = sources[i // 2 % 2][1]
        members = (pick(rnd, pool, rnd.choice([1, 2, 4, 6, 6, 6])) if i % 2
                   else build_team(data, pick(rnd, pool, rnd.choice([6, 12, 30]))).members)
        out.append(Case(members, rnd.choice([5, 50, 100]), (None, "offense", "balance", "stall")[i // 4 % 4]))
    for i in range(N_OPPONENTS):
        rnd = random.Random(2000 + i)
        settings, pool = sources[i % 2]
        o = opponent_sets(data, rnd.sample(opponent_species(data, settings), rnd.choice([1, 3, 6, 6])), settings)
        level = rnd.choice([50, 100])
        a = analyze(data, o, pick(rnd, pool, rnd.choice([2, 6, 12, 40])), level,
                    threats=opponent_threats(data, o, settings))
        out.append(Case(a.team.members, level, analysis=a))
    return out


@pytest.fixture(scope="module")
def texts(data, cases):
    return [c.text(data) for c in cases]


def test_every_claim_is_true(data, cases, texts):
    for case, text in zip(cases, texts):
        assert check(data, case, text) == [], text


def test_the_cases_reach_every_sentence(texts):
    """Otherwise the test above would prove nothing about a sentence that never appears."""
    everything = "\n".join(t for text in texts for t in text.values())
    for words in ["מנסה לנצח מהר", "בסגנון מאוזן", "מתישה את היריב לאט", "נבנתה במיוחד", "מי שתוקף", "מי שמגן",
                  "המלכודת Stealth Rock", "המלכודת Spikes", "המלכודת Toxic Spikes", "המלכודת Sticky Web",
                  "יוצא ומכניס במקומו", "נוח להחליף ממנו", "המהיר ביותר", "הפוקימונים של היריב", "את כל הפוקימונים",
                  "התוקף המרכזי", "ממשיכים עם", "שמתחזק עם", "שתוקף עם", "שולחים את", "מנצחת לאט", "שמנצח לבד",
                  "רק ", "גם נכנס בבטחה וגם מנצח", "החולשה הגדולה", "כדאי להכניס", "אין לקבוצה חולשה", "פוגע חזק", "פוקימון מהיר"]:
        assert words in everything, words


def test_every_trap_has_its_sentence(data):
    traps = {m["name"] for mid, m in data.moves.items() if "hazard" in mv.move_tags(data, mid)}
    assert traps == set(explain.TRAP_HE)


# ---- the proof: planted mistakes ---------------------------------------------------------------

def swaps(text, names):
    """(field, text) with one name replaced by another one, for every place a name appears."""
    pattern = re.compile(r"(?<![\w-])" + one_of(names) + r"(?![\w-])")
    names = sorted(names)
    for f in FIELDS:
        for m in pattern.finditer(text[f]):
            other = names[(names.index(m.group()) + 1) % len(names)]
            if other != m.group():
                yield f, text[f][:m.start()] + other + text[f][m.end():]


def test_planted_names_moves_types_and_numbers_are_caught(data, cases, texts):
    planted = {"member": 0, "opponent": 0, "move": 0, "type": 0, "number": 0}
    for i, (case, text) in enumerate(zip(cases, texts)):
        if i % 4 and not case.analysis:         # every 4th team is plenty
            continue
        members = {normalize(data.species[s.form]["name"]) for s in case.members}
        wrong = [("member", *x) for x in swaps(text, members)]
        if case.analysis:
            opps = {normalize(data.species[o.form]["name"]) for o in case.analysis.opponents}
            wrong += [("opponent", *x) for x in swaps(text, opps - members)]
        moves = {data.moves[m]["name"] for s in case.members for m in s.moves}
        wrong += [("move", *x) for x in swaps({**text, "idea": "", "watch_out": ""}, moves)]
        wrong += [("type", *x) for x in swaps({**text, "idea": "", "lead": "", "win": ""}, set(data.types))]
        for f in ("lead", "watch_out"):
            wrong += [("number", f, text[f][:m.start()] + str(int(m.group()) + d) + text[f][m.end():])
                      for m in re.finditer(r"(?<![\w-])\d+", text[f]) for d in (1, -1)]
        for kind, f, changed in wrong:
            assert check(data, case, {**text, f: changed}), (kind, changed)
            planted[kind] += 1
    assert min(planted.values()) >= 20, planted


def test_a_missing_or_added_sentence_is_caught(data, cases, texts):
    for case, text in list(zip(cases, texts))[-N_OPPONENTS - 10:]:
        lines = text["win"].split("\n")
        if len(lines) > 1:
            assert check(data, case, {**text, "win": "\n".join(lines[:-1])})
        assert check(data, case, {**text, "watch_out": text["watch_out"] + " הקבוצה חזקה מאוד."})


def caught(data, cases):
    return any(check(data, c, c.text(data)) for c in cases)


def test_old_bugs_in_the_facts_are_caught(data, cases, monkeypatch):
    """The same check on facts made wrong on purpose: base Speed, no setup bonus, wrong trap, cut lists."""
    teams, vs = cases[:N_TEAMS], cases[N_TEAMS:]
    with monkeypatch.context() as m:
        m.setattr(explain, "fighter", lambda _data, s, _level: s)
        m.setattr(explain, "speed", lambda s: s.bs[5])
        assert caught(data, teams)
    with monkeypatch.context() as m:
        m.setattr(explain, "SETUP_FACTOR", 1)
        assert caught(data, teams)
    with monkeypatch.context() as m:
        m.setitem(explain.TRAP_HE, "Sticky Web", explain.TRAP_HE["Spikes"].replace("Spikes", "Sticky Web"))
        assert caught(data, teams)
    with monkeypatch.context() as m:
        m.setattr(explain, "MAX_ANSWERS", 1)        # every beaten opponent would look like "only one beats it"
        assert caught(data, vs)
    with monkeypatch.context() as m:
        m.setitem(explain.RESULT, "counter", "Check")
        assert caught(data, vs)
