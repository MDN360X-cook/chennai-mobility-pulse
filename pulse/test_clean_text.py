import os, tempfile
import pipeline as p

link = '<a href="https://news.google.com/rss/articles/CBMi%s?oc=5" target="_blank">%s</a>&nbsp;&nbsp;<font color="#6f6f6f">%s</font>'
adyar = "Adyar Flyover Fully Closed Today - LiveChennai. " + link % ("x" * 300, "Adyar Flyover Fully Closed Today", "LiveChennai")
assert p.clean_text(adyar) == "Adyar Flyover Fully Closed Today - LiveChennai."
assert p.clean_text("Road <b>shut</b> &amp; dug up\n\n  Body text") == "Road shut & dug up\nBody text"
assert p.clean_text("speed < 10 km/h, delay > 5 min") == "speed < 10 km/h, delay > 5 min"      # not HTML
assert p.clean_text(None) == ""

p.DB = os.path.join(tempfile.mkdtemp(), "t.db"); con = p.db(); prompts = []
p.llm_json = lambda con, prompt: prompts.append(prompt)
p.verify = lambda *a: None
con.execute("INSERT INTO raw_posts(source,source_id,text,author_hash,posted_at,url,fetched_at) VALUES('news','a',?,'a',?,'',?)", (adyar, p.now_iso(), p.now_iso()))
con.commit(); p.process_batch(con)
assert "news.google.com" not in prompts[0] and "Adyar Flyover Fully Closed Today" in prompts[0]
assert "<" not in con.execute("SELECT text FROM raw_posts").fetchone()[0]       # the stored copy is repaired too
print("clean text ok")
