-- A 1x2 receiver under a round upper arm. The socket and the wrist
-- share one spar, so neither the cuff nor the hand holds the load.
function jointArm(x,z,y,side,upper,length,bend,sleeve,lower,hand,style)
  assert(side=="R" or side=="L","arm side R or L")
  assert(upper>=0 and upper<=6 and upper%1==0,"upper arm in whole bricks 0..6")
  assert(length==4 or length==6 or length==8,"forearm length 4, 6 or 8")
  assert(bend>=-45 and bend<=160,"arm bend -45..160")
  assert(length<8 or bend<=90,"use length 4 or 6 above 90 degrees for biceps clearance")
  assert(style==nil or style=="palm" or style=="glove","hand style palm or glove")
  technique("ball-elbow")
  local base=y-3*upper-1
  for i=1,upper do piece("drum",x,z,y-3*i,sleeve,"B") end
  local right=side=="R"
  -- With a raised fist, extend the bearing one stud past the biceps.
  if bend>90 then
    plate(right and x or x-1,z,base,3,2,sleeve)
    base=base-1
    x=x+(right and 1 or -1)
  end
  panel(right and x+1 or x,z,base,right and "P" or "Q",72,bend,function()
    section("Elbow")
    local t=right and 1 or 0
    piece("socket",t,-2,0,71,"R")
    plate(0,-length-1,1,2,length,lower)
    -- Limit the cantilever load on the socket by spanning the long version
    -- with two longer molded bows instead of three small slopes.
    if length<8 then piece("curve2",0,-3,2,lower,"F") end
    if length==6 then piece("curve2",0,-5,2,lower,"F") end
    if length==8 then
      piece("bow2",0,-4,2,lower,"F")
      piece("bow2",0,-7,2,lower,"F")
    end
    local wrist=-length-1
    if style=="glove" then
      piece("drum",0,wrist,2,hand,"B")
      piece("dome",0,wrist,5,hand,"B")
    elseif style=="palm" then
      plate(0,wrist-1,2,2,3,hand)
      piece("grille",0,wrist-1,3,hand,"B")
    else
      piece("disk",0,wrist,2,hand,"B")
      piece("coin",0,wrist,3,hand,"B")
    end
  end)
end

-- Keep the rear two rows level for the ankle. The toe is two plates
-- above the sole, leaving room for a tongue or a taller boot shaft.
function figureBoot(x,z,y,sole,upper)
  technique("curved-boot")
  plate(x,z,y,2,4,sole)
  brick(x,z,y+1,2,2,upper)
  piece("curve2",x,z+2,y+1,upper,"F")
end

-- The head stays designer-defined. Only the neck bearing and a spacer
-- below the jaw are fixed so a wider chin clears the pivot.
function tiltedNeck(x,z,y,angle,collar,skin,head)
  assert(math.abs(angle)==12 or math.abs(angle)==15,"neck pitch +/-12 or +/-15")
  technique("tilted-neck")
  panel(x,z,y,"H",collar,angle,function()
    section("head")
    brick(0,0,0,2,1,skin)
    head()
  end)
end
