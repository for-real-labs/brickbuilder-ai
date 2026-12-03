module("base")
fill(rect(0, 0, 8, 6), 0, "Dark_Tan", kind="plate")
module("walls")
for y in (1, 4, 7):
    fill(ring(0, 0, 8, 6, 1), y, "White")
module("flat roof")
fill(rect(0, 0, 8, 6), 10, "Red", kind="plate")
