import roads
# a point 10 m north of the middle of a west-east segment is ~11 m from it, not from either end
d = roads._seg_m(12.9001, 80.2, [80.19, 12.9], [80.21, 12.9]); assert 10 < d < 12, d
b = roads.nearest([{"geometry": {"paths": [[[80.19, 12.9], [80.21, 12.9]]]}, "attributes": {"road_name": "A"}},
                   {"geometry": {"paths": [[[80.19, 12.91], [80.21, 12.91]]]}, "attributes": {"road_name": "B"}}], 12.9001, 80.2)
assert b[1]["road_name"] == "A"
print("roads ok")
