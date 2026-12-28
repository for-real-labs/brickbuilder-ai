"""Broad design vocabulary for recall. These describe possible uses, never certified joints."""

VOCABULARY = (
    ("squirrel monkey bunny duckling teddy", "wildlife forest pet critter nature companion woodland park fauna garden miniature animal toy"),
    ("hair lower", "person figure character clothes costume silhouette human humanoid styling body outfit fashion doll garment dress skirt"),
    ("pie cake", "food bakery dessert snack meal kitchen pastry restaurant sweet treat celebration cake cooking"),
    ("electric", "power light lighting glow lamp energy electronics illuminated circuit glow decoration effect signal"),
    ("utensil", "accessory equipment handheld office workstation tool prop interior object desk device detail"),
    ("baseplate", "foundation base floor landscape terrain platform ground scene backing support pavement footprint"),

    (
        "plate",
        "base floor deck foundation platform support layering reinforcement sandwich patch bridge cap backing",
    ),
    (
        "tile",
        "paving smooth finish cover facing veneer mosaic trim flooring signage cladding skin accent",
    ),
    (
        "brick",
        "wall building structural masonry support pillar stack core solid block foundation architecture tower",
    ),
    (
        "slope",
        "incline ramp angle roof pitch diagonal cheek hillside ridge bevel fairing contour transition",
    ),
    (
        "wedge",
        "taper point triangle diagonal bevel nose wing tip corner angular hull swept edge",
    ),
    (
        "arch",
        "span bridge doorway lintel opening vault arcade tunnel entrance rounded gateway window curve",
    ),
    (
        "window pane glass shutter",
        "glazing opening facade building frame exterior wall sill architecture light interior inset house",
    ),
    (
        "door garage",
        "entrance gate doorway opening access hatch portal exit building facade wall passage enclosure",
    ),
    (
        "windscreen cockpit",
        "glazing glass window windshield driver cabin canopy pilot vehicle front shield enclosure visibility",
    ),
    (
        "panel",
        "cladding side wall enclosure surface shell skin cover facade screen partition divider fairing",
    ),
    (
        "bracket",
        "offset sideways corner perpendicular mount adapter direction support step edge junction alignment ledge",
    ),
    (
        "support",
        "pillar column stand brace upright foundation structure reinforcement tower staging pedestal frame prop",
    ),
    (
        "fence",
        "barrier railing border boundary garden enclosure balcony gate guard perimeter edge courtyard partition",
    ),
    (
        "stairs ladder slide",
        "climb ascent descent access level height vertical incline platform playground elevation route passage",
    ),
    (
        "castle",
        "fortress medieval tower defense battlement wall citadel rampart architecture fantasy palace keep stronghold",
    ),
    (
        "road",
        "street highway traffic lane transport driving pavement city vehicle intersection route infrastructure town",
    ),
    (
        "technical",
        "mechanism mechanical engineering machine linkage assembly chassis construction robotics structure system motion drivetrain",
    ),
    (
        "gear",
        "cog teeth transmission rotation torque drive ratio gearbox speed reduction mesh machinery wheel",
    ),
    (
        "axle",
        "shaft rotation torque drive spindle alignment rod axis hub drivetrain bearing machinery coupling",
    ),
    (
        "pin",
        "fastener peg joint alignment fixing rod dowel connector linkage hinge mounting attachment assembly",
    ),
    (
        "beam",
        "liftarm truss strut brace chassis frame link reinforcement support structure girder arm skeleton",
    ),
    (
        "hinge turntable",
        "pivot rotation swivel angle joint fold movement articulation swing axis turn adjustable mechanism",
    ),
    (
        "pneumatic",
        "air pressure cylinder actuator pump piston hose compressor motion hydraulic lifting machinery mechanism",
    ),
    (
        "wheel",
        "hub rim vehicle rolling circular rotation axle transport carriage chassis round cart mobility",
    ),
    (
        "tire",
        "tyre rubber tread traction grip road vehicle rolling wheel sidewall transport round contact",
    ),
    (
        "vehicle motorcycle bicycle",
        "transport chassis bodywork automotive driving travel mobility frame road ride exterior machine rolling",
    ),
    (
        "train",
        "rail railway railroad track locomotive carriage transit vehicle station freight rolling transport wagon",
    ),
    (
        "boat",
        "marine vessel water ship nautical ocean sailing hull deck harbor sea transport floating",
    ),
    (
        "aircraft helicopter wing",
        "aviation flight airplane air sky aerodynamic aircraft jet plane flying lift pilot airframe",
    ),
    (
        "engine propeller",
        "motor power propulsion thrust turbine machine rotation fan drive mechanical rotor vehicle machinery",
    ),
    (
        "bar",
        "rod rail shaft pole handle railing staff antenna grip mast support straight spindle",
    ),
    (
        "hose",
        "tube pipe cable conduit plumbing wire line routing flow tubing duct connection channel",
    ),
    (
        "chain string hook",
        "hanging suspension tether cable attachment link lifting rigging anchor crane line rope restraint",
    ),
    (
        "antenna",
        "aerial signal radio communication mast receiver transmitter sensor tower tip rod pole electronics",
    ),
    (
        "flag",
        "pennant banner cloth fabric sign symbol decoration marker emblem signal standard parade waving",
    ),
    (
        "magnet",
        "magnetic attraction coupling attachment metal holder train connection pickup crane lifting catch latch",
    ),
    (
        "dish",
        "bowl saucer radar reflector concave circular dome shield curved plate round antenna lens",
    ),
    (
        "cone",
        "taper nose tip point horn spire cap rocket funnel turret round narrowing profile",
    ),
    (
        "cylinder",
        "tube column barrel tower pillar tank drum round circular pipe curved shaft body",
    ),
    (
        "container",
        "storage cargo holder box vessel supplies equipment interior load carrying receptacle bin compartment",
    ),
    (
        "tap",
        "faucet spout sink water plumbing valve kitchen handle nozzle pipe dispenser bathroom flow",
    ),
    (
        "plant",
        "vegetation foliage garden botanical nature greenery landscape forest leaf flower stem tree organic",
    ),
    (
        "rock",
        "stone mineral geology terrain natural mountain cave cliff landscape rough boulder crystal scenery",
    ),
    (
        "wave",
        "energy effect motion splash flame magic power dynamic action burst streak animated flowing",
    ),
    (
        "large",
        "armor plate protective shell shield body covering suit defense plating robot shoulder chest costume",
    ),
    (
        "figure",
        "minifigure character person human humanoid costume miniature roleplay scene outfit accessory detail figurine portrait anatomy",
    ),
    (
        "hero arm leg shoulder torso appendage",
        "limb anatomy body character robot humanoid action figure pose joint silhouette movement articulated",
    ),
    (
        "hand",
        "palm wrist fingers thumb grasp grip hold gesture arm limb anatomy person human",
    ),
    (
        "skull bone",
        "skeleton anatomy fossil remains creature head spooky monster dinosaur halloween pirate undead horror",
    ),
    (
        "accessories",
        "miniature prop accessory decoration ornament figure detail accent scene embellishment doll character diorama",
    ),
    (
        "projectile",
        "launcher missile shot rocket ammunition action flight weapon firing battle cannon dart attack",
    ),
    (
        "barb horn cattle",
        "point spike animal claw tusk fang tooth talon tapered sharp creature tip curved",
    ),
    (
        "tail",
        "rear fin end extension balance taper silhouette back profile tip appendage trailing shape",
    ),
    (
        "ball",
        "sphere orb round globe circular curved dome bead spherical smooth marble volume center",
    ),
    (
        "carrot banana apple cherries bread croissant pumpkin egg ice hot turkey",
        "food meal snack edible kitchen market grocery picnic restaurant lunch cooking cafe produce",
    ),
    (
        "fish crab lobster starfish dolphin octopus clam",
        "marine aquatic ocean sea underwater wildlife animal coast water aquarium beach creature nautical",
    ),
    (
        "cat dog rat horse elephant",
        "mammal animal wildlife creature legs nature zoo fauna miniature character diorama body scene",
    ),
    (
        "owl bird chicken",
        "animal creature wing flying wildlife nature fauna airborne flight feather silhouette character perched",
    ),
    (
        "bat",
        "mammal wings nocturnal flying cave night wildlife animal creature halloween flight silhouette fauna",
    ),
    (
        "frog",
        "pond swamp amphibian jumping garden water animal wildlife creature nature wetland fauna miniature",
    ),
    (
        "dinosaur dragon",
        "animal creature reptile monster fantasy nature wildlife character organic silhouette fauna beast body",
    ),
)


def family(name):
    words = name.lower().replace(",", " ").split()
    if not words:
        return ""
    if "cake" in words:
        return "cake"
    if words[0] == "1":
        return "wheel" if "wheel" in words else "barb"
    if (
        words[0] == "technical"
        and len(words) > 1
        and words[1] in {"gear", "axle", "pin", "beam", "turntable"}
    ):
        return words[1]
    return words[0]


ROLES = {key: labels for keys, labels in VOCABULARY for key in keys.split()}
