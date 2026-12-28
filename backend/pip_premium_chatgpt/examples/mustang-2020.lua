-- Red 2020 Ford Mustang. The body is 18 studs wide between the flared wheel arches.
local red,black,graphite,silver=4,0,72,80
section("rolling frame")
local car=roadFrame(0,-22,25,red,black,silver,0,"sport")
section("sculpted sides")
roadSides(car,red)
section("fastback cabin")
roadCabin(car,40,19,black,red,"L")
section("long hood")
roadHood(car,true,nil,graphite)
section("grille and headlights")
roadNose(car,47,10,"pony")
section("triple taillights")
roadTail(car,"triple",36,"pony")
