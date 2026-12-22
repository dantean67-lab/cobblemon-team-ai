# CLAUDE.md — Cobblemon Team AI (בונה הקבוצות לקובלמון)

Permanent rules for every stage of this project. Read before doing anything.

## 0. Who we work with
- The owner, Eitan, is not a programmer and never edits code by hand. Never ask him to edit files. Do everything yourself.
- He tests on a Samsung Galaxy S23 Ultra, so every screen must work well at about 390px width.
- Free tools only: GitHub free, Streamlit Community Cloud, Groq free API (Stage 3 only). No paid services or APIs.
- If something in a prompt turns out wrong or impossible, don't quietly work around it. Do the closest correct thing and list it in the report.

## 1. Core principle: DATA DECIDES, AI EXPLAINS
- Every Pokémon fact (types, stats, abilities, learnsets, moves, type chart, items) comes from the data files in /data. Never hard-code facts from memory.
- Team selection, sets and scores come from deterministic, unit-tested Python. Same input gives the same output (break ties by species id).
- The language model (Stage 3, Groq) only *explains*. It never decides team members, moves, items or abilities.

## 2. UI language
- All UI text is in Hebrew and RTL.
- Pokémon, move, item, ability, nature and type names stay in English (wrap them in `<span dir="ltr">`).
- Do not put `direction: rtl` on the whole Streamlit root — it breaks widgets. Apply RTL to text blocks, labels, tabs and the sidebar only.

## 3. Secrets
- `GROQ_API_KEY` lives only in `st.secrets`.
- `.streamlit/secrets.toml` is git-ignored and never committed.

## 4. Tests and pushing
- Run `pytest` before every push. Never push failing tests.
- The app never downloads anything at runtime (its only network call is the Groq explanation, after a press). Data is refreshed only by `python scripts/update_data.py` (needs Node at update time only).

## 5. Reporting
- At the end of every stage, STOP and write a Hebrew report in `reports/STAGE<N>_REPORT.md` (wrapped in `<div dir="rtl">`) and in the terminal. Do not start the next stage.

## 6. The plan (all stages are done: 1, 2A, 2B, 3A, 3B; reports in `reports/`)
- **Stage 1:** structure, data, RTL layout, tab 1 ("הקבוצה שלי") working without the LLM, tests.
- **Stage 2:** tabs 2 ("קבוצה מאפס") and 3 ("נגד יריב"), reusing the engine (must-include, style weights, custom candidate pools).
- **Stage 3 (3A + 3B):** Groq Hebrew strategy plus validation (any move, ability or item it names that isn't in the team data gets regenerated once, then removed), Showdown export, polish, Hebrew README, deploy to Streamlit Community Cloud.

## 7. Groq explanation (Stage 3B)
- Model `openai/gpt-oss-120b`, called with `requests` (no SDK). Sent only when the user presses "✨ הסבר אסטרטגיה".
- Groq's free limits (checked 2026-12-22): 10 requests a minute, 100 a day, 8,000 tokens a minute, 200,000 tokens a day,
  shared by ALL of Eitan's apps on the same Groq account. One request is about 1,500 tokens in, up to 1,500 out.
- This app stops at `DAILY_LIMIT = 40` requests a day (`engine/explain_service.py`; in memory, all users together, UTC
  day, regenerations count, a restart resets it). Validated explanations are cached by the exact facts; failures never.
- Every answer is validated against the team's facts, regenerated at most once, then repaired. No key, a timeout, an
  error, a 429 or the daily stop shows the automatic Hebrew text (`fallback_fields`). The team is always shown.
- Never print, log or display the key or the request headers.

## 8. Layout
- `app.py` — Streamlit entry point
- `engine/` — pure Python, no Streamlit imports: data_loader, types, stats, legality, moves, sets, scoring, search,
  damage, threats, matchup (tab 3), showdown (export), explain (facts, vocabulary, validation, automatic text),
  explain_service (cache, daily stop, one regeneration), groq_client (the only network call in the app)
- `ui/` — Streamlit/HTML helpers: rtl_css, cards, heatmap, matchup_view, sidebar, sprites, url_state (the selection and
  settings in the page URL), explain_view (the button and the explanation box)
- `scripts/` — dev tools, never run by the app: `update_data.py` (downloads raw data, builds `data/processed/`),
  `check_sprites.py` (run after every data update: lists missing sprites), `phone_check.py` (the whole flow as a phone,
  with the fake Groq client of `fake_groq_app.py`), `screenshot*.py` (older screenshots)
- `tests/` — pytest, no network
