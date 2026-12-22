"""Runs one explanation: cache -> Groq -> validation -> one regeneration -> repair or fallback.

One ExplainService is shared by every user of the app (ui/explain_view.py keeps it in st.cache_resource),
because Groq's free limits are shared too. No Streamlit and no network here: `ask` does the request."""
from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime, timezone

from .explain import (SCHEMA, Explanation, Vocabulary, build_messages, facts_key, fallback, parse_answer,
                      repair, validate)
from .groq_client import GroqError

DAILY_LIMIT = 40        # Groq requests a day for this app, all users together; regenerations count too
CACHE_SIZE = 500        # validated explanations kept in memory


def _utc_day() -> str:
    return datetime.now(timezone.utc).date().isoformat()


class ExplainService:
    def __init__(self, vocab: Vocabulary, ask: Callable[[str, list[dict], dict], str],
                 daily_limit: int = DAILY_LIMIT, today: Callable[[], str] = _utc_day):
        self.vocab, self.ask, self.daily_limit, self.today = vocab, ask, daily_limit, today
        self._cache: OrderedDict[str, Explanation] = OrderedDict()
        self._running: dict[str, threading.Lock] = {}
        self._lock = threading.Lock()
        self._day, self._used = "", 0

    @property
    def used_today(self) -> int:
        with self._lock:
            return self._used if self._day == self.today() else 0

    def _reserve(self) -> bool:
        """Count one request before it is sent; False when today's requests are used up."""
        with self._lock:
            day = self.today()
            if day != self._day:
                self._day, self._used = day, 0
            if self._used >= self.daily_limit:
                return False
            self._used += 1
            return True

    def _cached(self, key: str) -> Explanation | None:
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            return self._cache.get(key)

    def _save(self, key: str, exp: Explanation) -> None:
        with self._lock:
            self._cache[key] = exp
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)

    def explain(self, facts: dict, api_key: str | None) -> Explanation:
        """Never raises for a Groq problem: the worst case is the automatic text with a reason."""
        key = facts_key(facts)
        hit = self._cached(key)
        if hit:
            return hit
        if not api_key:
            return fallback(facts, "no_key")
        with self._lock:
            running = self._running.setdefault(key, threading.Lock())
        try:
            with running:   # two users asking about the same team at once: one request
                return self._cached(key) or self._generate(facts, key, api_key)
        finally:
            with self._lock:
                self._running.pop(key, None)

    def _generate(self, facts: dict, key: str, api_key: str) -> Explanation:
        answer, problems = {}, []
        for _attempt in range(2):
            if not self._reserve():
                return fallback(facts, "daily")
            try:
                text = self.ask(api_key, build_messages(facts, [p.message for p in problems]), SCHEMA)
            except GroqError as e:
                if e.kind != "bad_json":
                    return fallback(facts, e.kind, e.retry_after)
                text = ""
            answer = parse_answer(text)
            problems = validate(answer, facts, self.vocab)
            if not problems:
                break
        exp = repair(answer, problems, facts, self.vocab)
        if exp.ai_fields:       # everything shown as AI text passed the validation
            self._save(key, exp)
        return exp


__all__ = ["ExplainService", "DAILY_LIMIT"]
