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


def demo():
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
