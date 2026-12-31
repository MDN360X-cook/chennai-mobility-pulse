"""
Categories and keywords that CUMTA staff can change without a code change (the "Categories & keywords" page).

taxonomy.py holds the defaults and the tested reading rules. This file keeps them in the database, applies every change with a history entry
that can be undone, and hands the result back to taxonomy.py (tx.apply), which the reading, the filters and the reports use.

    a default category or keyword can be hidden or switched off, never lost      "Restore defaults" brings all of them back
    a category added by staff can be deleted only while nothing uses it          else it is hidden
    a keyword added by staff wins over the built-in rules                        a default one that is off is blanked out before the rules read
"""
import json, os, re, sqlite3
import taxonomy as tx

MAX_SEARCHES = int(os.getenv("KEYWORD_SEARCHES") or 4)       # extra news searches per fetch for keywords added by staff
WORDS_PER_SEARCH = 6
APPLY_MAX = 50                                               # stored posts one keyword may send back to the AI: 5 requests
LANGS = ("english", "tamil", "tanglish")
AGENCIES = ("MTC", "CMRL", "Southern Railway", "GCTP", "GCC", tx.PLANNING, tx.NO_AGENCY)
KEYS = {"tax_mains": ("id", "label", "label_ta", "icon", "position", "hidden", "is_default"),
        "tax_subs": ("id", "main", "label", "label_ta", "authority", "position", "hidden", "is_default"),
        "tax_keywords": ("id", "sub", "word", "lang", "type", "enabled", "is_default", "added_at")}


class CategoryError(ValueError):
    pass


_seen = {}                                                   # which database and which change taxonomy.py was last given


def init(con):
    """Create and fill the tables once, and give taxonomy.py the current list. Safe to run again: it changes nothing that is there."""
    con.executescript("""
    CREATE TABLE IF NOT EXISTS tax_mains(id TEXT PRIMARY KEY, label TEXT, label_ta TEXT, icon TEXT, position INTEGER, hidden INTEGER DEFAULT 0, is_default INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS tax_subs(id TEXT PRIMARY KEY, main TEXT, label TEXT, label_ta TEXT, authority TEXT, position INTEGER, hidden INTEGER DEFAULT 0, is_default INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS tax_keywords(id INTEGER PRIMARY KEY AUTOINCREMENT, sub TEXT, word TEXT, lang TEXT, type TEXT, enabled INTEGER DEFAULT 1, is_default INTEGER DEFAULT 0,
        added_at TEXT, UNIQUE(sub, word, type));
    CREATE TABLE IF NOT EXISTS tax_history(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, actor TEXT, what TEXT, changes TEXT, undone_at TEXT);
    """)
    have = lambda t: con.execute(f"SELECT count(*) FROM {t} WHERE is_default=1").fetchone()[0]
    words = [(s, w, lang) for s, by in tx.KEYWORDS.items() for lang, line in by.items() for w in line.split("|")]
    if (have("tax_mains"), have("tax_subs"), have("tax_keywords")) != (len(tx.DEFAULT_MAINS), len(tx.DEFAULT_SUBS), len(words)):
        for n, (i, en, ta, icon) in enumerate(tx.DEFAULT_MAINS):
            con.execute("INSERT OR IGNORE INTO tax_mains VALUES(?,?,?,?,?,0,1)", (i, en, ta, icon, n))
        for n, s in enumerate(tx.DEFAULT_SUBS.values()):
            con.execute("INSERT OR IGNORE INTO tax_subs VALUES(?,?,?,?,?,?,0,1)", (s["id"], s["main"], s["label"], s["label_ta"], s["authority"], n))
        con.executemany("INSERT OR IGNORE INTO tax_keywords(sub, word, lang, type, enabled, is_default) VALUES(?,?,?,'include',1,1)", words)
        con.commit()
        _seen.clear()
    where = con.execute("PRAGMA database_list").fetchone()[2]
    mark = (where, *con.execute("SELECT max(id), count(undone_at) FROM tax_history").fetchone())
    if _seen.get("mark") != mark:
        load(con)
        _seen["mark"] = mark


def load(con):
    rows = lambda t, order: [dict(zip(KEYS[t], r)) for r in con.execute(f"SELECT {', '.join(KEYS[t])} FROM {t} ORDER BY {order}")]
    tx.apply(rows("tax_mains", "position"), rows("tax_subs", "position"), rows("tax_keywords", "id"))


# ---------------------------------------------------------------- changing it
def _row(con, table, i):
    r = con.execute(f"SELECT {', '.join(KEYS[table])} FROM {table} WHERE id=?", (i,)).fetchone()
    return list(r) if r else None


def _write(con, table, i, row):
    con.execute(f"DELETE FROM {table} WHERE id=?", (i,))
    if row:
        con.execute(f"INSERT INTO {table}({', '.join(KEYS[table])}) VALUES({','.join('?' * len(row))})", row)


def _save(con, actor, what, edits):
    """Apply [(table, id, {column: value} | a whole row | None to delete)] as one change that can be undone."""
    import pipeline as p
    log = []
    try:
        for table, i, new in edits:
            before = _row(con, table, i)
            after = [new.get(k, v) for k, v in zip(KEYS[table], before)] if isinstance(new, dict) else new
            if after != before:
                _write(con, table, i, after)
                log.append([table, i, before, after])
    except sqlite3.IntegrityError:
        con.rollback()
        raise CategoryError("That keyword is already on this subcategory.")
    if log:
        con.execute("INSERT INTO tax_history(at, actor, what, changes) VALUES(?,?,?,?)", (p.now_iso(), (actor or "").strip()[:60] or "Staff", what, json.dumps(log, ensure_ascii=False)))
    con.commit()
    init(con)
    return {"changed": bool(log), "what": what}


def _label(text, what="name"):
    text = re.sub(r"\s+", " ", text or "").strip()
    if not 2 <= len(text) <= 60 or not re.search(r"[^\W\d_]", text):
        raise CategoryError(f"Write a {what} of 2 to 60 characters.")
    return text


def _get(con, table, i):
    r = _row(con, table, i)
    if not r:
        raise CategoryError("That entry is no longer there. Reload the page.")
    return dict(zip(KEYS[table], r))


def in_use(con, sub):
    return sum(con.execute(f"SELECT count(*) FROM {t} WHERE sub_category=?", (sub,)).fetchone()[0] for t in ("incidents", "incident_days", "planned_events"))


def _new_id(con, table):
    n = [int(m.group(1)) for r in con.execute(f"SELECT id FROM {table}") if (m := re.fullmatch(r"custom_(\d+)", r[0]))]
    # an ID is never used twice, also not after a deletion: old links and the history still point at it
    old = [int(x) for r in con.execute("SELECT changes FROM tax_history") for x in re.findall(rf'"{table}", "custom_(\d+)"', r[0])]
    return f"custom_{max(n + old, default=0) + 1}"


def _place_in_list(con, table, where, args):
    return [r[0] for r in con.execute(f"SELECT id FROM {table} WHERE {where} ORDER BY position, id", args)]


def add_main(con, actor, label="", label_ta="", **_):
    label = _label(label)
    i = _new_id(con, "tax_mains")
    n = con.execute("SELECT max(position) FROM tax_mains").fetchone()[0] + 1
    return {**_save(con, actor, f"Added the category {label}", [("tax_mains", i, [i, label, label_ta.strip()[:60] or label, "road", n, 0, 0])]), "id": i}


def add_sub(con, actor, main="", label="", label_ta="", authority="", **_):
    label, m = _label(label), _get(con, "tax_mains", main)
    if any(s["main"] == main and s["label"].casefold() == label.casefold() for s in tx.SUBS.values()):
        raise CategoryError(f"{m['label']} already has a subcategory with this name.")
    i = _new_id(con, "tax_subs")
    n = con.execute("SELECT max(position) FROM tax_subs").fetchone()[0] + 1
    who = authority if authority in AGENCIES else tx.AGENCY_OF.get(main, tx.NO_AGENCY)
    return {**_save(con, actor, f"Added {m['label']} › {label}", [("tax_subs", i, [i, main, label, label_ta.strip()[:60] or label, who, n, 0, 0])]), "id": i}


def _table(kind):
    if kind not in ("main", "sub"):
        raise CategoryError("Say whether it is a category or a subcategory.")
    return "tax_mains" if kind == "main" else "tax_subs"


def rename(con, actor, kind="", id="", label="", label_ta="", **_):
    t = _table(kind); r = _get(con, t, id)
    label = _label(label)
    return _save(con, actor, f"Renamed {r['label']} to {label}", [(t, id, {"label": label, "label_ta": _label(label_ta, "Tamil name") if label_ta.strip() else r["label_ta"]})])


def hide(con, actor, kind="", id="", hidden=True, **_):
    t = _table(kind); r = _get(con, t, id)
    if id == tx.NOWHERE:
        raise CategoryError("Uncategorised stays: it holds the reports that fit nowhere else.")
    if kind == "main" and hidden and not any(m["id"] not in (id, tx.NOWHERE) and not m["hidden"] for m in tx.mains()):
        raise CategoryError("At least one category must stay visible.")
    return _save(con, actor, f"{'Hid' if hidden else 'Showed'} {r['label']}", [(t, id, {"hidden": int(bool(hidden))})])


def move(con, actor, kind="", id="", by=0, **_):
    t = _table(kind); r = _get(con, t, id)
    ids = _place_in_list(con, t, "main=?" if kind == "sub" else "id != ?", (r["main"] if kind == "sub" else tx.NOWHERE,))
    if id not in ids:
        raise CategoryError("Uncategorised is always last.")
    a = ids.index(id); b = a + (1 if by > 0 else -1)
    if not 0 <= b < len(ids):
        return {"changed": False, "what": ""}
    places = [_get(con, t, i)["position"] for i in ids]
    ids[a], ids[b] = ids[b], ids[a]
    return _save(con, actor, f"Moved {r['label']} {'down' if by > 0 else 'up'}", [(t, i, {"position": n}) for i, n in zip(ids, places)])


def delete(con, actor, kind="", id="", **_):
    t = _table(kind); r = _get(con, t, id)
    if r["is_default"]:
        raise CategoryError("A default category can be hidden, not deleted.")
    subs = [id] if kind == "sub" else _place_in_list(con, "tax_subs", "main=?", (id,))
    used = sum(in_use(con, s) for s in subs)
    if used:
        raise CategoryError("Reports use it, so it can only be hidden.")
    words = [k[0] for s in subs for k in con.execute("SELECT id FROM tax_keywords WHERE sub=?", (s,)).fetchall()]
    return _save(con, actor, f"Deleted {r['label']}", [("tax_keywords", k, None) for k in words] + [("tax_subs", s, None) for s in subs] + ([("tax_mains", id, None)] if kind == "main" else []))


def _word(con, word, lang, type, sub, skip=None):
    word = re.sub(r"\s+", " ", (word or "").replace('"', " ")).strip().lower()
    if not 2 <= len(word) <= 50 or not re.search(r"[^\W\d_]", word):
        raise CategoryError("Write a word or short phrase of 2 to 50 characters.")
    if type not in ("include", "exclude"):
        raise CategoryError("The type is include or exclude.")
    if sub not in tx.SUBS:
        raise CategoryError("Choose a subcategory.")
    # the letters decide between Tamil and the rest; only a person can tell Tanglish from English
    lang = "tamil" if tx.TAMIL.search(word) else lang if lang in ("english", "tanglish") else "english"
    for r in con.execute("SELECT id, sub, is_default, type FROM tax_keywords WHERE word=? AND id != ?", (word, skip or 0)):
        if r["sub"] == sub:
            raise CategoryError("That keyword is already on this subcategory." + (" It is a default one: switch it on." if r["is_default"] else ""))
        if type == r["type"] == "include" and not r["is_default"]:
            raise CategoryError(f"That keyword already belongs to {tx.label(r['sub'])}.")
    return word, lang


def add_keyword(con, actor, sub="", word="", lang="", type="include", **_):
    import pipeline as p
    word, lang = _word(con, word, lang, type, sub)
    old = [int(x) for r in con.execute("SELECT changes FROM tax_history") for x in re.findall(r'"tax_keywords", (\d+)', r[0])]
    i = max([con.execute("SELECT max(id) FROM tax_keywords").fetchone()[0] or 0] + old) + 1
    return {**_save(con, actor, f"Added the {type} keyword “{word}” to {tx.label(sub)}", [("tax_keywords", i, [i, sub, word, lang, type, 1, 0, p.now_iso()])]), "id": i}


def edit_keyword(con, actor, id=0, word="", lang="", type="", **_):
    r = _get(con, "tax_keywords", id)
    if r["is_default"]:
        raise CategoryError("A default keyword can be switched off. Add your own beside it.")
    word, lang = _word(con, word or r["word"], lang or r["lang"], type or r["type"], r["sub"], skip=id)
    return _save(con, actor, f"Changed the keyword “{r['word']}” to “{word}”", [("tax_keywords", id, {"word": word, "lang": lang, "type": type or r["type"]})])


def switch_keyword(con, actor, id=0, enabled=True, **_):
    r = _get(con, "tax_keywords", id)
    return _save(con, actor, f"Switched {'on' if enabled else 'off'} “{r['word']}” in {tx.label(r['sub'])}", [("tax_keywords", id, {"enabled": int(bool(enabled))})])


def delete_keyword(con, actor, id=0, **_):
    r = _get(con, "tax_keywords", id)
    if r["is_default"]:
        raise CategoryError("A default keyword can be switched off, not deleted.")
    return _save(con, actor, f"Deleted the keyword “{r['word']}” from {tx.label(r['sub'])}", [("tax_keywords", id, None)])


def restore_defaults(con, actor, **_):
    """Default names, order, visibility and keywords as they were delivered. What staff added stays."""
    edits = [("tax_mains", i, {"label": en, "label_ta": ta, "position": n, "hidden": 0}) for n, (i, en, ta, _icon) in enumerate(tx.DEFAULT_MAINS)]
    edits += [("tax_subs", s["id"], {"label": s["label"], "label_ta": s["label_ta"], "authority": s["authority"], "position": n, "hidden": 0}) for n, s in enumerate(tx.DEFAULT_SUBS.values())]
    edits += [("tax_keywords", r[0], {"enabled": 1}) for r in con.execute("SELECT id FROM tax_keywords WHERE is_default=1 AND enabled=0").fetchall()]
    return _save(con, actor, "Restored the defaults", edits)


def undo(con, actor, id=0, **_):
    import pipeline as p
    h = con.execute("SELECT * FROM tax_history WHERE id=?", (id,)).fetchone()
    if not h or h["undone_at"]:
        raise CategoryError("That change was already undone.")
    changes = json.loads(h["changes"])
    for table, i, _before, after in changes:
        if _row(con, table, i) != after:
            raise CategoryError("Something here was changed again later. Undo the later change first.")
        if after and not _before and table == "tax_subs" and in_use(con, i):
            raise CategoryError("Reports already use this subcategory. Hide it instead.")
        if after and not _before and table != "tax_keywords":
            child = ("tax_keywords", "sub") if table == "tax_subs" else ("tax_subs", "main")
            if con.execute(f"SELECT 1 FROM {child[0]} WHERE {child[1]}=?", (i,)).fetchone():
                raise CategoryError("Something was added inside it later. Undo or delete that first.")
    con.execute("UPDATE tax_history SET undone_at=? WHERE id=?", (p.now_iso(), id))
    return _save(con, actor, "Undid: " + h["what"], [(t, i, before) for t, i, before, _after in reversed(changes)])


OPS = {f.__name__: f for f in (add_main, add_sub, rename, hide, move, delete, add_keyword, edit_keyword, switch_keyword, delete_keyword, restore_defaults, undo)}


# ---------------------------------------------------------------- trying a keyword on stored posts
def _posts(con, days=7):
    """Posts people or papers wrote in the last days. Railway records and old TomTom rows are data, not posts."""
    import pipeline as p
    return con.execute("SELECT p.source, p.source_id, p.text, p.url, p.posted_at, p.reject_reason, p.processed, r.incident_id, i.sub_category, i.review_status, i.reviewed_by FROM raw_posts p "
                       "LEFT JOIN incident_reports r ON r.source=p.source AND r.source_id=p.source_id LEFT JOIN incidents i ON i.id=r.incident_id "
                       "WHERE p.source NOT IN ('tomtom', 'railway', 'demo') AND COALESCE(p.is_test, 0)=0 AND p.posted_at > ? ORDER BY p.posted_at DESC", (p._since(days=days),)).fetchall()


def test(con, word="", sub="", type="include", lang="", **_):
    """What a keyword would match among the stored posts of the last 7 days, before it is saved."""
    word = re.sub(r"\s+", " ", (word or "").replace('"', " ")).strip().lower()
    if len(word) < 2:
        raise CategoryError("Write a word or short phrase of 2 to 50 characters.")
    rx, posts = tx.word_rx(word), _posts(con)
    hits = [r for r in posts if rx.search(tx.prep(r["text"]).lower())]
    warn = None
    if len(hits) > max(20, len(posts) * 0.1) or word in tx.COMMON:
        warn = f"“{word}” is very common. It matches {len(hits)} of {len(posts)} posts, so it says little about the kind of problem. Try a longer phrase."
    return {"word": word, "matches": len(hits), "posts": len(posts), "days": 7, "warning": warn, "examples": [
        {"text": tx.prep(r["text"]).strip()[:180], "source": r["source"], "url": r["url"], "posted_at": r["posted_at"], "incident_id": r["incident_id"],
         "now": tx.label(r["sub_category"]) if r["sub_category"] else "Waiting" if not r["processed"] else "Not used"} for r in hits[:10]]}


def apply(con, id=0, confirm=False, **_):
    """Use a saved keyword on stored posts. Counted first; done only with `confirm`. Incidents are marked for a person to check, never changed,
    and one a reviewer decided is left alone. Posts that were not used are read again by the AI, which still decides."""
    import pipeline as p
    k = _get(con, "tax_keywords", id)
    rx = tx.word_rx(k["word"])
    hits = [r for r in _posts(con) if rx.search(tx.prep(r["text"]).lower())]
    fits = (lambda s: s != k["sub"]) if k["type"] == "include" else (lambda s: s == k["sub"])
    decided = lambda r: r["reviewed_by"] or (r["review_status"] or "pending") != "pending"
    check = sorted({r["incident_id"] for r in hits if r["incident_id"] and not decided(r) and fits(r["sub_category"])})
    old = (p.datetime.now(p.timezone.utc) - p.timedelta(hours=p.HISTORY_HOURS)).isoformat()
    again = [r for r in hits if k["type"] == "include" and not r["incident_id"] and r["processed"] and r["posted_at"] > old]
    out = {"word": k["word"], "matches": len(hits), "check": len(check), "read_again": min(len(again), APPLY_MAX), "left_out": max(0, len(again) - APPLY_MAX),
           "ai_requests": -(-min(len(again), APPLY_MAX) // 10), "done": False}
    if confirm:
        note = f"The keyword “{k['word']}” " + (f"suggests {tx.label(k['sub'])}" if k["type"] == "include" else f"says it is not {tx.label(k['sub'])}")
        con.executemany("UPDATE incidents SET category_note=?, updated_at=? WHERE id=?", [(note, p.now_iso(), i) for i in check])
        con.executemany("UPDATE raw_posts SET processed=0, reject_reason=NULL, llm_tries=0, next_try=NULL WHERE source=? AND source_id=?",
                        [(r["source"], r["source_id"]) for r in again[:APPLY_MAX]])
        con.commit()
        out["done"] = True
    return out


# ---------------------------------------------------------------- searches for the words staff added
def searches():
    """-> ([(query, 'en' or 'ta')], words that did not fit). At most MAX_SEARCHES a fetch, newest words first."""
    out, left = [], []
    by = {"en": [], "ta": []}
    for w, lang in tx.added_words():
        by["ta" if lang == "tamil" else "en"].append(w)
    groups = [(hl, ws[i:i + WORDS_PER_SEARCH]) for hl, ws in by.items() for i in range(0, len(ws), WORDS_PER_SEARCH)]
    for hl, ws in groups:
        if len(out) < MAX_SEARCHES:
            out.append((("Chennai (" if hl == "en" else "சென்னை (") + " OR ".join(f'"{w}"' for w in ws) + ")", hl))
        else:
            left += ws
    return out, left


def public(con):
    """What the page shows."""
    import collectors as c
    words = {}
    for r in con.execute(f"SELECT {', '.join(KEYS['tax_keywords'])} FROM tax_keywords ORDER BY is_default, id"):
        words.setdefault(r["sub"], []).append({**dict(r), "enabled": bool(r["enabled"]), "is_default": bool(r["is_default"])})
    n = dict(con.execute("SELECT sub_category, count(*) FROM incidents WHERE sub_category IS NOT NULL AND COALESCE(review_status, 'pending') != 'merged' GROUP BY 1").fetchall())
    mine, left = searches()
    return {"mains": [{**m, "subs": [{**{k: s[k] for k in ("id", "label", "label_ta", "authority", "hidden", "is_default")}, "stored": n.get(s["id"], 0), "in_use": bool(in_use(con, s["id"])),
                                      "keywords": words.get(s["id"], [])} for s in tx.subs_of(m["id"])]} for m in tx.mains()],
            "history": [{**{k: r[k] for k in ("id", "at", "actor", "what")}, "undone": bool(r["undone_at"])} for r in con.execute("SELECT * FROM tax_history ORDER BY id DESC LIMIT 50")],
            "searches": {"standard": len(c.FEEDS) + len(c.DIRECT_FEEDS) + len(c.TRANSIT_SEARCHES) + len(c.TOWN_SEARCHES), "keyword": len(mine), "limit": MAX_SEARCHES, "waiting": left},
            "agencies": AGENCIES}
