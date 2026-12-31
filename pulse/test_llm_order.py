"""
Offline check of which LLM answers first (no network):   python test_llm_order.py
Groq is the main model; Gemini is a safety net used only when Groq fails and a Gemini key is set.
"""
import os, tempfile
import requests
import pipeline as p


def http_error(code):
    r = requests.Response(); r.status_code = code; r.headers["retry-after"] = "1"
    return requests.HTTPError(f"{code}", response=r)


def run(groq, gemini, key):
    p.DB = os.path.join(tempfile.mkdtemp(), "t.db")
    con = p.db()
    calls = []
    p._groq = lambda prompt: (calls.append("groq"), groq())[1]
    p._gemini = lambda prompt: (calls.append("gemini"), gemini())[1]
    slept = []
    p.time.sleep = lambda s: slept.append(s)
    if key: os.environ["GEMINI_API_KEY"] = "x"
    else: os.environ.pop("GEMINI_API_KEY", None)
    out = p.llm_json(con, "prompt-" + str(len(slept)) + str(id(calls)))
    return out, calls, slept


def boom(code):
    def f():
        raise http_error(code)
    return f


def second_model():
    """The first Groq model answers 400 (its answer was not valid JSON): the second one is asked, once."""
    real, post, asked, room = p._groq, p.requests.post, [], []
    def fake(url, json=None, **k):
        asked.append(json["model"]); room.append(json["max_completion_tokens"])
        r = requests.Response(); r.status_code = 400 if len(asked) == 1 else 200
        r._content = b'{"error": {"code": "json_validate_failed", "message": "x"}}' if len(asked) == 1 else b'{"choices": [{"message": {"content": "{}"}}]}'
        return r
    os.environ.update(GROQ_API_KEY="x", GROQ_MODEL="small", GROQ_FALLBACK_MODEL="big")
    p.requests.post = fake
    try:
        assert real("hello") == "{}" and asked == ["small", "big"], asked
        assert room[0] == 8000 and room[1] + 5 / 3.3 <= 8000, room                   # the bigger model gets only the room that is left
    finally:
        p.requests.post = post


def halves():
    """Ten posts that are too long for one request are asked five and five, and each answer stays with its own post."""
    p.DB = os.path.join(tempfile.mkdtemp(), "h.db")
    con, real, sizes = p.db(), p._groq, []
    def groq(prompt):
        n = prompt.count("Pothole number")
        sizes.append(n)
        if n > 5:
            raise p.TooLong("big")
        nums = [int(x) for x in __import__("re").findall(r"Pothole number (\d+)", prompt)]
        return __import__("json").dumps({"results": [{"i": i, "is_mobility": True, "sub_category": "pothole", "summary": f"Pothole number {k}", "location_mentions": []} for i, k in enumerate(nums)]})
    p._groq = groq
    os.environ.pop("GEMINI_API_KEY", None)
    try:
        got, ok = p._ask(con, [{"text": f"Pothole number {k} on our street", "source": "news", "source_id": str(k), "url": "", "posted_at": "2026-12-30T05:00:00+00:00"} for k in range(10)])
    finally:
        p._groq = real
    assert ok and sizes == [10, 5, 5] and [got[i]["summary"] for i in range(10)] == [f"Pothole number {k}" for k in range(10)], (sizes, got)


def demo():
    second_model()
    halves()
    ok = lambda: '{"a": 1}'
    out, calls, _ = run(ok, ok, key=True)
    assert out == {"a": 1} and calls == ["groq"], calls                       # Groq answers: Gemini never called
    out, calls, slept = run(boom(429), ok, key=True)
    assert out == {"a": 1} and calls == ["groq", "gemini"] and not slept, (calls, slept)   # Groq out of quota: straight to Gemini
    out, calls, slept = run(boom(429), ok, key=False)
    assert out is None and calls == ["groq"] * 3 and slept, (calls, slept)    # no Gemini key: old behaviour, wait and retry Groq
    out, calls, _ = run(boom(429), boom(503), key=True)
    assert out is None and calls[0] == "groq" and calls.count("gemini") == 3, calls   # both down: caller falls back to rules
    print("ok")


if __name__ == "__main__":
    demo()
