import weather
assert weather.verdict([0, 0, 0, 0, 0, 0])["level"] == "none"
assert weather.verdict([0, 0, 0.2, 0, 0, 0])["level"] == "light"
v = weather.verdict([0, 3, 2, 1, 0, 0]); assert v["level"] == "rain" and v["mm_3h"] == 1 and v["mm_6h"] == 6
print("weather ok")
