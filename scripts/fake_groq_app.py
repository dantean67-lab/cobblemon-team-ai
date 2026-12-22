"""The real app with a fake Groq client, for scripts/phone_check.py. Never sends anything to Groq.

    streamlit run scripts/fake_groq_app.py --secrets.files <a file with GROQ_API_KEY = "test">

The fake answers with the automatic text of the same facts, marked with one extra sentence, so it goes
through the real request, validation and display code."""
import json
import runpy
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine import groq_client  # noqa: E402
from engine.explain import fallback_fields  # noqa: E402

MARK = "בהצלחה בקרב!"     # not in the automatic text, so phone_check.py can tell them apart


class FakeRequests:
    Timeout = groq_client.requests.Timeout

    @staticmethod
    def post(_url, **kw):
        time.sleep(0.5)
        fields = fallback_fields(json.loads(kw["json"]["messages"][1]["content"].split("\n")[0]))
        fields["idea"] += " " + MARK

        class Reply:
            status_code, headers = 200, {}

            @staticmethod
            def json():
                return {"choices": [{"message": {"content": json.dumps(fields, ensure_ascii=False)}}]}
        return Reply


groq_client.requests = FakeRequests
runpy.run_path(str(ROOT / "app.py"), run_name="__main__")
