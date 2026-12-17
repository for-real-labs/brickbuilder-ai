"""Surface fittings on a powered vehicle's engine compartment. Useful for detailed diesel locomotives,
highway trucks, buses and the machinery spaces of motor ships including ocean liners, cargo ships,
research vessels and icebreakers, even when the brief names only the vehicle. On container ships the
aft accommodation tower carries the funnel casing. A city transit bus has rear service panels
and rooftop ventilation equipment. A ship has grouped intakes near the funnel. Use it for a new build
or work on the equipment itself. Gliders, sailing dinghies, electric sports cars without an engine
compartment, scenery, simple silhouettes and paint-only changes do not need this construction.
"""

# Ocean Explorer uses ribbed wall bricks and a pair of roof grilles around its machinery.
# Reserve these spaces before filling the surrounding panels. Adapt only the relevant calls.
# A bare 2x2 area of engine-room roof, behind the bridge and beside the funnel:
vehicle_fitting(0, 1, 0, "vented_housing", color="Light_Bluish_Grey")
# In a locomotive hood, leave 1x2 gaps at the edge of the wall course. Keep doors and glazing clear.
for station in (0, 3, 6):
    vehicle_fitting(4, 1, station, "wall_louver", color="Dark_Green", facing="right")
# On a six-wide truck the radiator occupies the middle four studs, with one stud on either side for lamps.
