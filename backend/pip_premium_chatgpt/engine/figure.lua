-- A 1x2 receiver under a round upper arm. The socket and the wrist
-- share one spar, so neither the cuff nor the hand holds the load.
function jointArm(x,z,y,side,upper,length,bend,sleeve,lower,hand,style)
  assert(side=="R" or side=="L","arm side R or L")
  assert(upper>=0 and upper<=6 and upper%1==0,"upper arm in whole bricks 0..6")
  assert(length==4 or length==6 or length==8,"forearm length 4, 6 or 8")
  assert(bend>=-45 and bend<=160,"arm bend -45..160")
  assert(length<8 or bend<=90,"use length 4 or 6 above 90 degrees for biceps clearance")
  local shaped=style=="cuff" or style=="mitt"
  assert(style==nil or style=="palm" or style=="glove" or shaped,"hand style palm, glove, cuff or mitt")
  if shaped then
    assert(length<=6 and bend<=125,"cuff or mitt needs length 4 or 6 and bend <=125")
  end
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
    if shaped then
      -- Shift the local origin down one plate to wrap the underside of
      -- the hand. The jig calculates the pivot from the socket itself.
      -- Keep at most five parts beyond the single-stud socket connection.
      technique("wrapped-wrist")
      local wrist=-length-1
      piece("socket",t,-2,1,71,"R")
      plate(0,wrist,2,2,length,lower)
      if length==4 then piece("curve2",0,-3,3,lower,"F")
      else piece("bow2",0,-5,3,lower,"B") end
      if style=="mitt" then
        plate(-1,wrist,3,4,2,hand)
        piece("curve2",-1,wrist,4,hand,"L")
        piece("curve2",1,wrist,4,hand,"R")
      else
        piece("undercurve",0,wrist,0,hand,"B")
        plate(0,wrist-1,3,2,3,hand)
        piece("grille",0,wrist-1,4,hand,"B")
      end
      return
    end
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

-- Replace two adjacent columns of a supporting wall with side studs.
-- Mount at the top of the band so every size lands on whole plates.
function contourPanel(x,z,y,dir,width,height,color,band)
  assert(dir=="F" or dir=="B" or dir=="L" or dir=="R","panel faces F B L R")
  assert(width==2 or width==4,"panel width 2 or 4 studs")
  assert(height==5 or height==10 or height==15,"panel height 5, 10 or 15 plates")
  technique("contour-panel")
  local rows=height/5
  panel(x,z,y+height-5,dir,color,0,function()
    local left=1-width/2
    plate(left,0,0,width,2*rows,color)
    for i=0,rows-1 do
      local c=(i==rows-1 and band) or color
      if width==4 then
        piece("curve2",-1,2*i,1,c,"L")
        piece("curve2",1,2*i,1,c,"R")
      else
        piece("curve2",0,2*i,1,c,i==0 and "B" or "F")
      end
    end
  end)
end

-- A load-bearing 2x2 core with short curved skins and a smooth knuckle cap.
function paddedHand(x,z,y,side,band,hand)
  assert(side=="R" or side=="L","hand side R or L")
  technique("padded-hand")
  piece("disk",x,z,y,band,"F")
  plate(x-1,z,y+1,4,2,hand)
  box(x-1,z,y+2,4,2,5,hand)
  plate(x-1,z,y+7,4,2,hand)
  piece("curve2",x-1,z,y+8,hand,"L")
  piece("curve2",x+1,z,y+8,hand,"R")
  contourPanel(x,z+1,y+2,"F",4,5,hand)
  contourPanel(x,z,y+2,"B",4,5,hand)
  contourPanel(side=="R" and x-1 or x+2,z,y+2,side=="R" and "L" or "R",2,5,hand)
end

-- Set the ankle back from a broad, sloped toe. Leave the cuff to the designer.
function broadBoot(x,z,y,sole,upper)
  technique("broad-boot")
  plate(x,z,y,4,6,sole)
  plate(x,z,y+1,4,6,upper)
  brick(x,z,y+2,4,2,upper)
  plate(x,z+2,y+2,4,1,upper)
  for a=x,x+2,2 do
    piece("bow2",a,z+3,y+2,upper,"F")
    piece("cheese2",a,z+2,y+3,upper,"F")
  end
end

function uniformLegs(rise,legs)
  assert(rise>=20 and rise<=45 and rise%5==0,"inseam 20..45 plates in steps of five")
  local hip=5+rise
  section("Boots and legs")
  for _,x in ipairs({-3,1}) do
   broadBoot(x-1,0,0,0,0)
   box(x,0,5,2,2,rise,legs)
   for i=0,rise-1,15 do
    for _,dir in ipairs({"F","B"}) do contourPanel(x,dir=="F" and 1 or 0,5+i,dir,2,math.min(15,rise-i),legs,i==0 and 0 or legs) end
   end
  end
  section("Hips")
  box(-3,-1,hip,6,4,5,legs)
  return hip+5
end

function serviceJacket(waist,shirt,gold)
  technique("uniform-jacket")
  local shoulder=waist+19
  section("Belt")
  box(-3,-1,waist,6,4,3,0)
  face(-1,2,waist,"F",0,"square",gold)
  face(0,2,waist,"F",0,"square",gold)
  for _,x in ipairs({-3,2}) do face(x,2,waist,"F",0,"lamp",0,72) end
  section("Torso jacket")
  local y=waist+3
  box(-3,-1,y,6,4,16,shirt)
  for _,x in ipairs({-3,1}) do
   face(x,2,y+3,"F",shirt,"panel",shirt,0)
  end
  for i=0,3 do face(0,2,y+2+i*3,"F",shirt,"dot",71) end
  face(-2,2,y+10,"F",shirt,"flower",gold,14)
  face(2,2,y+10,"F",shirt,"square",15)
  for _,dir in ipairs({"L","R"}) do contourPanel(dir=="L" and -3 or 2,0,y,dir,4,15,shirt) end
  section("Shoulders")
  box(-7,0,shoulder,14,2,3,shirt)
  box(-3,-1,shoulder,6,1,3,shirt)
  box(-3,2,shoulder,6,1,3,shirt)
  for _,x in ipairs({-7,5}) do piece("curve2",x,0,shoulder+3,shirt,x<0 and "L" or "R") end
  for _,x in ipairs({-5,3}) do tile(x,0,shoulder+3,2,2,0) end
  return shoulder
end

function portraitHead(shoulder,skin)
  section("Neck")
  piece("drum",-1,0,shoulder+3,skin)
  local head=shoulder+6
  section("Head")
  plate(-2,-1,head,4,4,skin)
  box(-2,-1,head+1,4,4,10,skin)
  for _,x in ipairs({-2,1}) do face(x,2,head+5,"F",skin,"recessedPupil",0) end
  face(-1,2,head+3,"F",skin,"square",skin)
  face(0,2,head+3,"F",skin,"square",skin)
  face(-2,0,head+3,"L",skin,"dot",skin)
  face(1,0,head+3,"R",skin,"dot",skin)
  paint(-2,-1,head+3,4,1,8,70)
  return head+11
end

function peakedCap(y,shirt,gold)
  local head=y-11
  section("Police cap")
  plate(-2,-1,head+11,4,4,0)
  plate(-2,2,head+12,4,2,0)
  plate(-2,-1,head+12,4,3,0)
  tile(-2,3,head+13,4,1,0)
  plate(-2,-1,head+13,4,4,0)
  box(-2,-1,head+14,4,4,5,shirt)
  face(-1,2,head+14,"F",shirt,"port",0,gold)
  plate(-3,-1,head+19,6,4,shirt)
  for _,x in ipairs({-3,-1,1}) do
   piece("curve2",x,-1,head+20,shirt,"B")
   piece("curve2",x,1,head+20,shirt,"F")
  end
end
