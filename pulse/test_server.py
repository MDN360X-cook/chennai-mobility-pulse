"""Server settings: the address check, protected endpoints, /healthz, one process only, daily backups. Starts a real server on a free port with an
empty database, no collectors and no AI keys."""
import json, os, re, socket, sqlite3, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
import settings

# ---- the address and the keys
for k in ("REVIEW_KEY", "SYNC_KEY", "UVICORN_HOST"): os.environ.pop(k, None)
def refused(host):
    try: settings.check(host); return ""
    except SystemExit as e: return str(e)
assert all(not refused(h) for h in ("127.0.0.1", "localhost", "::1", "127.0.1.1"))
assert "REVIEW_KEY and SYNC_KEY are" in refused("0.0.0.0") and refused("192.168.1.5") and refused("127.0.0.1.evil.org")
os.environ["REVIEW_KEY"] = "r"; assert "SYNC_KEY is" in refused("0.0.0.0")
os.environ["SYNC_KEY"] = " "; assert refused("0.0.0.0")                    # blank is not a key
os.environ["SYNC_KEY"] = "s"; assert not refused("0.0.0.0")
assert settings.listening_on(["uvicorn", "app:app", "--host", "0.0.0.0"]) == "0.0.0.0" and settings.listening_on(["x", "--host=1.2.3.4"]) == "1.2.3.4"
assert settings.is_local(settings.listening_on(["uvicorn", "app:app", "--port", "8000"]))      # what start.bat runs
assert settings.origin_ok(None, "a") and settings.origin_ok("https://a.org", "a.org") and settings.origin_ok("http://localhost:8000", "x") and not settings.origin_ok("https://evil.org", "a.org")

# ---- a backup a day, 7 kept, hand-made copies untouched
d = tempfile.mkdtemp(); db = os.path.join(d, "pulse.db")
con = sqlite3.connect(db); con.execute("CREATE TABLE t(a)"); con.execute("INSERT INTO t VALUES(1)"); con.commit(); con.close()
b = os.path.join(d, "backups"); os.makedirs(b); open(os.path.join(b, "pulse_before_phase1.db"), "w").close()
t = datetime(2026, 12, 20, 20, 0, tzinfo=timezone.utc)                       # already the 21st in Chennai
for i in range(10): assert settings.daily_backup(db, t + timedelta(days=i))
assert settings.daily_backup(db, t + timedelta(days=9)) is None
assert sorted(os.listdir(b)) == [f"daily_2026-12-{x}.db" for x in range(24, 31)] + ["pulse_before_phase1.db"], os.listdir(b)
assert sqlite3.connect(os.path.join(b, "daily_2026-12-30.db")).execute("SELECT a FROM t").fetchone() == (1,)

# ---- a running server
def port():
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); return s.getsockname()[1]
P, data = port(), tempfile.mkdtemp()
env = {**os.environ, "PULSE_DB": os.path.join(data, "s.db"), "PULSE_PORT": str(P), "PULSE_HOST": "127.0.0.1", "NO_COLLECTORS": "1", "REVIEW_KEY": "review-secret", "SYNC_KEY": "sync-secret",
       "PYTHONIOENCODING": "utf-8", **{k: "" for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "TOMTOM_KEY", "YT_API_KEY", "RAILRADAR_API_KEY", "BSKY_HANDLE")}}
def call(path, body=None, method=None, **headers):
    r = urllib.request.Request(f"http://127.0.0.1:{P}{path}", data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(r, timeout=20) as x: return x.status, json.loads(x.read() or "null")
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or "null")
srv = subprocess.Popen([sys.executable, "serve.py"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(80):
        try: got = call("/healthz"); break
        except OSError: time.sleep(0.5)
    assert got[0] == 200 and got[1]["ok"] and got[1]["worker"] and got[1]["last_fetch"] is None and got[1]["stuck"] is None, got
    # every endpoint that changes data asks for a key, except the two report forms; a new endpoint is found here by itself
    spec, seen = call("/openapi.json")[1], []
    for path, ops in spec["paths"].items():
        for m in set(ops) - {"get", "head"}:
            seen.append(path)
            if path in ("/report", "/api/problem"): continue
            schema = ops[m]["requestBody"]["content"]["application/json"]["schema"]
            ref = (schema.get("$ref") or next(x["$ref"] for x in schema["anyOf"] if "$ref" in x)).split("/")[-1]
            props = spec["components"]["schemas"][ref]
            body = {k: {"integer": 1, "boolean": True}.get(props["properties"][k].get("type"), "x") for k in props.get("required", [])}
            code, ans = call(re.sub(r"\{\w+\}", "1", path), body, m.upper())
            assert code == 403 and "key" in ans["detail"], (path, code, ans)
            assert call(re.sub(r"\{\w+\}", "1", path), {**body, "key": "wrong"}, m.upper())[0] == 403, path
    assert {"/report", "/api/problem", "/api/sync", "/api/commitments", "/api/incidents/{inc_id}/pin", "/api/interactions/draft", "/api/interactions/opt-out", "/api/planned/{event_id}/action"} <= set(seen), seen
    ok = {"title": "Padi bridge ready by March 2027", "place": "Velachery", "actor": "A", "key": "review-secret"}
    assert call("/api/commitments", ok, Origin="https://evil.org")[0] == 403 and call("/api/commitments", ok)[0] == 200
    codes = [call("/report", {"text": f"Velachery road flooded {i}"})[0] for i in range(6)]
    assert codes == [200] * 5 + [429], codes
    # a second process on the same database refuses to start; so does an open address without keys
    two = subprocess.run([sys.executable, "serve.py"], env={**env, "PULSE_PORT": str(port())}, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert two.returncode and "one process only" in two.stderr, two.stderr[-500:]
    bare = {**env, "PULSE_HOST": "0.0.0.0", "PULSE_DB": os.path.join(data, "o.db"), "SYNC_KEY": "", "REVIEW_KEY": ""}
    for cmd in (["serve.py"], ["-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", str(port())]):
        x = subprocess.run([sys.executable, *cmd], env=bare, capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert x.returncode and "Not started: the host is 0.0.0.0" in x.stderr, x.stderr[-500:]
finally:
    srv.kill(); srv.wait()
print("server ok")
