import collectors as c
html = '''<div class="tgme_widget_message" data-post="chennai/101"><div class="tgme_widget_message_text">Heavy traffic jam on OMR near Sholinganallur</div><time datetime="2026-11-06T01:00:00+00:00"></time></div>
<div class="tgme_widget_message" data-post="chennai/102"><div class="tgme_widget_message_text">Beautiful temple sculpture</div><time datetime="2026-11-06T02:00:00+00:00"></time></div>
<div class="tgme_widget_message" data-post="chennai/103"><time datetime="2026-11-06T03:00:00+00:00"></time></div>'''
m = c.parse_tg(html)
assert [x[0] for x in m] == [101, 102, 103] and m[0][2].startswith("2026-11-06T01") and m[2][1] == "", m
assert c.MOBILITY.search(m[0][1]) and not c.MOBILITY.search(m[1][1])
print("telegram ok")
