"""Stage 3B explanation: facts, validation, service and the UI. Only fake clients, no network."""
import json
import random
from pathlib import Path

import pytest
import requests
from streamlit.testing.v1 import AppTest

from engine import groq_client
from engine.explain import (FIELDS, ROLE_HE, SCHEMA, Vocabulary, build_messages, facts_key, fallback_fields,
                            normalize, opponent_facts, parse_answer, split_sentences, team_facts, validate)
from engine.explain_service import DAILY_LIMIT, ExplainService
from engine.groq_client import GroqError, ask_groq
from engine.legality import Settings, allowed_species, opponent_species
from engine.matchup import analyze, opponent_sets, opponent_threats
from engine.scoring import style_weights
from engine.search import build_team
from engine.sets import build_candidates
from ui import explain_view
from ui.explain_view import AI_CAPTION, AUTO_CAPTION, BUTTON, caption_he, explanation_html

APP = str(Path(__file__).resolve().parent.parent / "app.py")
KEY = "gsk_TESTONLY_not_a_real_key_12345"


def mon(name, types, item, ability, moves, role="phys_att", nature="Jolly"):
    return {"name": name, "types": types, "item": item, "ability": ability, "role": ROLE_HE[role],
            "nature": nature, "moves": moves}


FACTS = {
    "team_size": 3,
    "team": [
        mon("Garchomp", ["Dragon", "Ground"], "Life Orb", "Rough Skin",
            [["Earthquake", "Ground", "Physical"], ["Swords Dance", "Normal", "Status"], ["Outrage", "Dragon", "Physical"]]),
        mon("Rotom-Wash", ["Electric", "Water"], "Leftovers", "Levitate",
            [["Volt Switch", "Electric", "Special"], ["Hydro Pump", "Water", "Special"]], "pivot", "Bold"),
        mon("Charizard-Mega-X", ["Fire", "Dragon"], "Charizardite X", "Tough Claws",
            [["Flare Blitz", "Fire", "Physical"], ["U-turn", "Bug", "Physical"]]),
    ],
    "shared_weaknesses": [{"type": "Ice", "weak": 2, "resist": 1, "resisted_by": ["Rotom-Wash"]}],
    "hits_hard": ["Fire", "Steel"], "no_strong_hit_on": ["Fairy"],
    "speed_control": ["Garchomp"], "pivot": "Rotom-Wash",
    "lead": {"name": "Rotom-Wash", "why": "pivot"},
    "main_attacker": {"name": "Garchomp", "move": "Earthquake", "setup_move": "Swords Dance"},
}
FACTS3 = {**FACTS,
          "opponents": [{"name": "Dragapult", "types": ["Dragon", "Ghost"], "ability": "Infiltrator",
                         "moves": ["Dragon Darts", "Hex"]}],
          "matchups": [{"vs": "Dragapult", "answers": [["Garchomp", "Check", "Outrage", 1, "Dragon Darts"]]}]}
GOOD = {
    "idea": "הקבוצה תוקפת חזק עם Garchomp ועם Charizard-Mega-X.",
    "lead": "כדאי לפתוח עם Rotom-Wash. הוא עמיד ויוצא עם Volt Switch.",
    "win": "Garchomp מתחזק עם Swords Dance ואז תוקף עם Earthquake.",
    "watch_out": "יש 2 פוקימונים שחלשים ל-Ice. מול מהלך כזה מכניסים את Rotom-Wash.",
}


@pytest.fixture(scope="module")
def vocab(data):
    return Vocabulary(data)


class Fake:
    """Returns the given answers in order (the last one repeats); an exception is raised."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, key, messages, schema):
        self.calls.append(messages)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        return a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)


def run(vocab, fake, facts=FACTS, **kw):
    service = ExplainService(vocab, fake, **kw)
    return service.explain(facts, KEY), service


def messages_of(vocab, text, facts=FACTS, field="win"):
    return [p.message for p in validate({**GOOD, field: text}, facts, vocab)]


# ---- validation ------------------------------------------------------------------------------

def test_good_answer_is_accepted(vocab):
    assert validate(GOOD, FACTS, vocab) == []


@pytest.mark.parametrize("text", [
    "Garchomp תוקף עם Ice Beam.",                          # foreign move
    "כדאי להוסיף את Blissey לקבוצה.",                      # foreign Pokémon
    "Garchomp מחזיק Choice Band.",                         # foreign item
    "ל-Garchomp יש Intimidate.",                           # foreign ability
    "ל-Garchomp יש טבע Modest.",                           # foreign nature
    "הקבוצה חלשה ל-Psychic.",                              # foreign type (and move)
    "Rotom-Wash תוקף עם Earthquake.",                      # credited to the wrong Pokémon
    "ל-Garchomp יש Levitate.",
    "Rotom-Wash מחזיק Life Orb.",
    "Garchomp ו-Rotom-Wash תוקפים עם Flare Blitz.",        # belongs to neither of the two
    "Garchomp הוא Counter טוב.",                           # no matchups in tab 1, and nobody has the move
    "זו קבוצת Stall איטית.",                               # not the style, and nobody has the ability
    "Garchomp לוקח 37 אחוז נזק.",                          # number
    "Garchomp פוגע פי ½ בלבד.",
    "Garchomp <b>חזק</b> מאוד.", "Garchomp **חזק** מאוד.", "- Garchomp תוקף ראשון.",
    "Garchomp is a very strong attacker here.",            # not Hebrew
    "Garchomp תוקף עם Erthquake.",                         # misspelled name
    "Garchomp מאוד сильный בקרב הזה.",
    "", "   ",
])
def test_bad_text_is_caught(vocab, text):
    assert messages_of(vocab, text)


@pytest.mark.parametrize("text", [
    "Garchomp תוקף עם Earthquake, ו-Rotom-Wash יוצא עם Volt Switch.",
    "Charizard יוצא עם U‑turn וחוזר.",                     # base name of a Mega, U+2011 hyphen
    "המהלך Earthquake חזק מאוד.",                          # no Pokémon named: the team has it
    "וGarchomp תוקף ב-earthquake כשאפשר.",
    "מהלכי Fire ו-Steel לא מפחידים, KO מגיע מהר.",
    "עם Swords Dance, ל-Garchomp יש Setup ואז KO.",
])
def test_good_text_passes(vocab, text):
    assert messages_of(vocab, text) == []


def test_words_with_two_meanings(vocab):
    assert messages_of(vocab, "Garchomp הוא Counter טוב נגד Dragapult.", FACTS3) == []
    assert messages_of(vocab, "זו קבוצת Stall איטית.", {**FACTS, "style": "stall"}) == []

    def with_move(name, typ="Normal", item="Leftovers", ability="Static"):
        return {**FACTS, "team": [mon("Snorlax", ["Normal"], item, ability, [[name, typ, "Status"]])]}
    ok = "Snorlax משתמש ב-{} כל הזמן."
    assert not validate({f: ok.format("Rest") for f in FIELDS}, with_move("Rest"), vocab)
    assert validate({f: ok.format("Rest") for f in FIELDS}, with_move("Curse"), vocab)
    assert not validate({f: ok.format("Metronome") for f in FIELDS}, with_move("Metronome"), vocab)
    assert not validate({f: ok.format("Metronome") for f in FIELDS}, with_move("Curse", item="Metronome"), vocab)
    assert not validate({f: ok.format("Stall") for f in FIELDS}, with_move("Curse", ability="Stall"), vocab)
    assert not validate({f: ok.format("Counter") for f in FIELDS}, with_move("Counter"), vocab)
    assert not validate({f: ok.format("Psychic") for f in FIELDS}, with_move("Psychic"), vocab)
    # the type is in the facts, so the word fits as a type
    assert not validate({f: "Snorlax חלש ל-Psychic מאוד." for f in FIELDS}, with_move("Curse", "Psychic"), vocab)


def test_opponents_moves_belong_to_the_opponents(vocab):
    assert messages_of(vocab, "Dragapult מסוכן עם Dragon Darts.", FACTS3) == []
    assert messages_of(vocab, "Garchomp מנצח 1 על 1 את Dragapult עם Outrage.", FACTS3) == []
    assert messages_of(vocab, "Garchomp תוקף עם Dragon Darts.", FACTS3)
    assert messages_of(vocab, "Dragapult מסוכן עם Dragon Darts.")            # tab 1 knows no opponents


def test_names_with_dots_and_curly_quotes(vocab):
    text = normalize("Mr. Mime חזק. Farfetch’d מהיר! סוף")
    assert split_sentences(text, vocab) == ["Mr. Mime חזק.", "Farfetch'd מהיר!", "סוף"]
    assert [f.text for f in vocab.find(normalize("Psychic Fangs, Rotom-Wash, Charizard-Mega-X, Flabébé"))] == \
        ["Psychic Fangs", "Rotom-Wash", "Charizard-Mega-X", "Flabébé"]


# ---- real facts ------------------------------------------------------------------------------

def test_facts_and_fallback_on_real_teams(data, vocab):
    """The automatic text passes our own validation, and every request stays small."""
    rnd = random.Random(7)
    for settings in (Settings(), Settings.all_on()):
        allowed, opps = allowed_species(data, settings), opponent_species(data, settings)
        cases = []
        for i in range(8):
            cands = build_candidates(data, rnd.sample(allowed, rnd.choice([1, 3, 12, 30])), settings)
            members = build_team(data, cands).members
            cases += [team_facts(data, members, 50), team_facts(data, members, 50, ("offense", "balance", "stall")[i % 3])]
            o = opponent_sets(data, rnd.sample(opps, rnd.choice([1, 6])), settings)
            cases.append(opponent_facts(data, analyze(data, o, cands, 50, threats=opponent_threats(data, o, settings)), 50))
        for facts in cases:
            text = fallback_fields(facts)
            assert set(text) == set(FIELDS) and validate(text, facts, vocab) == [], text
            messages = build_messages(facts)
            # measured with the model's tokenizer: 3.4 characters per token, so this is about 1,500 tokens
            assert sum(len(m["content"]) for m in messages) < 5200
            assert json.loads(messages[1]["content"]) == facts


def test_facts_follow_the_engine(data):
    settings = Settings()
    cands = build_candidates(data, allowed_species(data, settings), settings)
    members = build_team(data, cands, weights=style_weights("stall")).members
    facts = team_facts(data, members, 50, "stall")
    assert facts["style"] == "stall" and len(facts["team"]) == 6
    for f, s in zip(facts["team"], members):
        assert f["name"] == data.species[s.form]["name"] and f["nature"] == s.nature
        assert f["item"] == data.items[s.item]["name"] and f["ability"] == data.abilities[s.ability]["name"]
        assert [m[0] for m in f["moves"]] == [data.moves[m]["name"] for m in s.moves]
    assert facts_key(facts) == facts_key(team_facts(data, members, 50, "stall"))
    assert facts_key(facts) != facts_key(team_facts(data, members, 50))


# ---- service ---------------------------------------------------------------------------------

def test_good_answer_is_shown_and_cached(vocab):
    fake = Fake(GOOD)
    exp, service = run(vocab, fake)
    assert exp.fields == GOOD and exp.ai_fields == FIELDS and caption_he(exp) == AI_CAPTION
    assert service.explain(json.loads(json.dumps(FACTS)), KEY) == exp
    assert len(fake.calls) == 1 and service.used_today == 1
    service.explain({**FACTS, "style": "offense"}, KEY)       # other facts: another request
    assert len(fake.calls) == 2


def test_foreign_move_regenerates_exactly_once(vocab):
    fake = Fake({**GOOD, "win": "Garchomp תוקף עם Ice Beam."}, GOOD)
    exp, service = run(vocab, fake)
    assert exp.fields == GOOD and len(fake.calls) == 2 and service.used_today == 2
    assert "rejected" not in fake.calls[0][1]["content"]
    assert 'win: "Ice Beam" is not in the facts' in fake.calls[1][1]["content"]


def test_second_failure_removes_only_the_bad_sentence(vocab):
    bad = {**GOOD, "win": GOOD["win"] + " Rotom-Wash תוקף עם Earthquake."}
    fake = Fake(bad)
    exp, service = run(vocab, fake)
    assert len(fake.calls) == 2 and exp.fields == GOOD and exp.ai_fields == FIELDS
    assert '"Earthquake" does not belong to Rotom-Wash' in fake.calls[1][1]["content"]
    service.explain(FACTS, KEY)
    assert len(fake.calls) == 2                                # what is shown is validated, so it is cached


def test_empty_field_gets_the_automatic_text(vocab):
    exp, _ = run(vocab, Fake({**GOOD, "win": "Garchomp תוקף עם Ice Beam."}))
    assert exp.fields["win"] == fallback_fields(FACTS)["win"] and exp.fields["idea"] == GOOD["idea"]
    assert exp.ai_fields == ("idea", "lead", "watch_out")
    assert AI_CAPTION in caption_he(exp) and AUTO_CAPTION in caption_he(exp) and "איך מנצחים" in caption_he(exp)


@pytest.mark.parametrize("answer,calls,words", [
    ("not json {", 2, "לא עברה את הבדיקה"), ("[1, 2]", 2, "לא עברה"), (GroqError("bad_json"), 2, "לא עברה"),
    ({"idea": 5}, 2, "לא עברה"),
    (GroqError("timeout"), 1, "לא ענה בזמן"), (GroqError("network"), 1, "חיבור"), (GroqError("http"), 1, "תקלה"),
    (GroqError("auth"), 1, "המפתח"), (GroqError("rate_limit", 17.2), 1, "בעוד 18 שניות"),
    (GroqError("rate_limit", 600), 1, "בעוד 10 דקות"), (GroqError("rate_limit"), 1, "כמה דקות"),
])
def test_failures_give_the_fallback_and_are_never_cached(vocab, answer, calls, words):
    fake = Fake(answer)
    exp, service = run(vocab, fake)
    assert exp.fields == fallback_fields(FACTS) and exp.ai_fields == ()
    assert caption_he(exp).startswith(AUTO_CAPTION) and words in caption_he(exp)
    assert len(fake.calls) == calls
    fake.answers = [GOOD]
    assert service.explain(FACTS, KEY).fields == GOOD          # the next press asks again


def test_missing_key_sends_nothing(vocab):
    fake = Fake(GOOD)
    service = ExplainService(vocab, fake)
    exp = service.explain(FACTS, None)
    assert exp.reason == "no_key" and exp.fields == fallback_fields(FACTS) and not fake.calls
    assert service.used_today == 0


def test_daily_stop_counts_regenerations(vocab):
    day = ["2026-12-22"]
    fake = Fake({**GOOD, "win": "Garchomp תוקף עם Ice Beam."})
    service = ExplainService(vocab, fake, daily_limit=3, today=lambda: day[0])
    service.explain(FACTS, KEY)                                 # 2 requests
    exp = service.explain({**FACTS, "style": "offense"}, KEY)   # the third; its regeneration is stopped
    assert exp.reason == "daily" and len(fake.calls) == 3 and service.used_today == 3
    assert service.explain({**FACTS, "style": "stall"}, KEY).reason == "daily" and len(fake.calls) == 3
    assert "מחר" in caption_he(exp)
    assert service.explain(FACTS, KEY).ai_fields                # cached explanations still work
    day[0] = "2026-12-23"
    fake.answers = [GOOD]
    assert service.explain({**FACTS, "style": "stall"}, KEY).fields == GOOD and service.used_today == 1
    assert DAILY_LIMIT == 40


def test_html_is_escaped_and_names_are_ltr(vocab):
    exp, _ = run(vocab, Fake(GOOD))
    evil = explain_view.Explanation({**exp.fields, "win": 'Garchomp <img src=x onerror="a()"> & <b>סוף</b>'}, FIELDS)
    out = explanation_html(evil, vocab)
    assert "<img" not in out and "<b>" not in out and "&lt;" in out and "&amp;" in out
    assert '<span dir="ltr">Garchomp</span>' in out


# ---- the HTTP module -------------------------------------------------------------------------

class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def reply(content):
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    return Resp(body={"choices": [{"message": {"content": text}}]})


def test_request_shape(monkeypatch):
    seen = {}

    def post(url, **kw):
        seen.update(kw, url=url)
        return reply("{}")
    monkeypatch.setattr(groq_client.requests, "post", post)
    assert ask_groq(KEY, build_messages(FACTS), SCHEMA) == "{}"
    body = seen["json"]
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions" and seen["timeout"] == 30
    assert seen["headers"] == {"Authorization": f"Bearer {KEY}"} and KEY not in json.dumps(body)
    assert {k: body[k] for k in ("model", "temperature", "reasoning_effort", "include_reasoning",
                                 "max_completion_tokens")} == \
        {"model": "openai/gpt-oss-120b", "temperature": 0.3, "reasoning_effort": "low", "include_reasoning": False,
         "max_completion_tokens": 1500}
    fmt = body["response_format"]
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"] is True
    schema = fmt["json_schema"]["schema"]
    assert schema["additionalProperties"] is False and schema["required"] == list(FIELDS) == list(schema["properties"])


@pytest.mark.parametrize("result,kind,wait", [
    (requests.Timeout(KEY), "timeout", None), (requests.ConnectionError(KEY), "network", None),
    (UnicodeEncodeError("latin-1", KEY, 0, 1, "x"), "network", None),
    (Resp(401), "auth", None), (Resp(500), "http", None), (Resp(200), "http", None), (Resp(200, {}), "http", None),
    (Resp(429, headers={"retry-after": "12"}), "rate_limit", 12.0), (Resp(429), "rate_limit", None),
    (Resp(400, {"error": {"code": "json_validate_failed"}}), "bad_json", None),
    (Resp(400, {"error": {"code": "other"}}), "http", None),
])
def test_http_errors_are_short_and_never_hold_the_key(monkeypatch, result, kind, wait):
    def post(*a, **kw):
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(groq_client.requests, "post", post)
    with pytest.raises(GroqError) as e:
        ask_groq(KEY, [], SCHEMA)
    assert e.value.kind == kind and e.value.retry_after == wait
    assert KEY not in repr(e.value) and e.value.__context__ is None and e.value.__cause__ is None


# ---- the app ---------------------------------------------------------------------------------

@pytest.fixture
def app(monkeypatch):
    """(AppTest with a built demo team, the list of request bodies, set_answer), with the AI text switched on."""
    monkeypatch.setattr(explain_view, "AI_EXPLANATION", True)
    explain_view.get_service.clear()
    sent, answer = [], [None]

    def post(url, **kw):
        sent.append(kw["json"])
        a = answer[0]
        if isinstance(a, Exception):
            raise a
        if callable(a):
            return reply(a(json.loads(kw["json"]["messages"][1]["content"].split("\n")[0])))
        return a
    monkeypatch.setattr(groq_client.requests, "post", post)

    def start(key=KEY, tab1=True):
        at = AppTest.from_file(APP, default_timeout=60)
        if key:
            at.secrets["GROQ_API_KEY"] = key
        at.run()
        if tab1:
            at.button(key="demo").click().run()
            at.button(key="build").click().run()
        assert not at.exception and not sent       # nothing is sent without a press
        return at

    yield start, sent, answer
    explain_view.get_service.clear()


def page(at):
    return "\n".join(str(x.value) for kind in ("markdown", "caption", "code", "info", "warning", "error")
                     for x in getattr(at, kind))


def test_app_shows_the_ai_text_once_per_team(app):
    start, sent, answer = app
    at = start()
    answer[0] = lambda facts: {**fallback_fields(facts), "idea": "זה טקסט מיוחד שנכתב לבדיקה הזאת."}
    assert at.button(key="explain_btn_tab1").label == BUTTON
    at.button(key="explain_btn_tab1").click().run()
    assert not at.exception and "זה טקסט מיוחד" in page(at) and AI_CAPTION in page(at)
    at.button(key="explain_btn_tab1").click().run()
    assert len(sent) == 1
    assert KEY not in page(at) and KEY not in json.dumps(sent)
    # another team: the old explanation disappears, and nothing is sent by itself
    at.multiselect(key="my_pokemon").set_value(["garchomp", "toxapex"]).run()
    at.button(key="build").click().run()
    assert "זה טקסט מיוחד" not in page(at) and len(sent) == 1


@pytest.mark.parametrize("bad,key", [
    (reply("{broken"), KEY), (requests.Timeout(KEY), KEY), (Resp(401), KEY),
    (Resp(429, headers={"retry-after": "30"}), KEY), (Resp(200), None),
])
def test_app_failures_keep_the_team_on_screen(app, bad, key):
    start, sent, answer = app
    at = start(key)
    answer[0] = bad
    at.button(key="explain_btn_tab1").click().run()
    assert not at.exception and not at.error
    text = page(at)
    assert text.count('class="poke-card"') == 6 and 'class="explain rtl"' in text and AUTO_CAPTION in text
    assert KEY not in text and len(sent) == (0 if key is None else 2 if isinstance(bad, Resp) and bad._body else 1)


def test_app_button_in_every_tab(app):
    start, sent, answer = app
    at = start()
    at.button(key="build2").click().run()
    at.button(key="t3_demo").click().run()
    at.button(key="t3_go").click().run()
    assert not at.exception and not sent
    answer[0] = fallback_fields
    for tab in ("tab1", "tab2", "tab3"):
        at.button(key=f"explain_btn_{tab}").click().run()
        assert not at.exception
    assert page(at).count('class="explain rtl"') == 3 and page(at).count(AI_CAPTION) == 3
    facts = [json.loads(b["messages"][1]["content"]) for b in sent]
    assert len(facts) == 3 and facts[1]["style"] == "balance" and "matchups" not in facts[0]
    assert [o["name"] for o in facts[2]["opponents"]] == [m["vs"] for m in facts[2]["matchups"]] and \
        len(facts[2]["matchups"]) == 6


def test_switched_off_nothing_is_sent(app, monkeypatch):
    """The default: the automatic text right after the team, with no button, no caption and no request."""
    start, sent, answer = app
    monkeypatch.undo()                          # the real switch
    assert explain_view.AI_EXPLANATION is False

    def post(*a, **kw):
        sent.append(kw)
        raise AssertionError("nothing may be sent")
    monkeypatch.setattr(groq_client.requests, "post", post)
    for key in (KEY, None):
        at = start(key)
        at.button(key="build2").click().run()
        at.button(key="t3_demo").click().run()
        at.button(key="t3_go").click().run()
        assert not at.exception and not sent
        text = page(at)
        assert text.count('class="explain rtl"') == 3 and "כדאי לפתוח עם" in text and "<br>נגד" in text
        assert AI_CAPTION not in text and AUTO_CAPTION not in text and "לחיצה על הכפתור" not in text
        assert not [b for b in at.button if b.label == BUTTON]


def test_parse_answer():
    assert parse_answer('{"idea": "א", "extra": 1, "win": null}') == {"idea": "א"}
    assert parse_answer("") == {} == parse_answer("null")
