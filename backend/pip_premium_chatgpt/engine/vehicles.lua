-- Sixteen-stud touring chassis. Origins are at the centre seam and
-- the rear edge. The floor leaves two clear pockets behind each axle.
-- Only the centre carries the full-depth floor. A recessed black sill
-- shown between the wheels leaves daylight under the bumper returns.
function touringFloor(x,z,paint,trim,rim,hub)
  plate(x-6,z+6,3,6,8,trim)
  plate(x,z+6,3,6,8,trim)
  plate(x-5,z+30,3,4,8,trim)
  plate(x-1,z+30,3,6,8,trim)
  for h=3,5 do plate(x-4,z+14,h,8,16,trim) end
  for _,k in ipairs({{6,4},{12,2},{30,3},{35,3}}) do
    for _,h in ipairs({4,5}) do
      if k[1] < 30 then
        plate(x-5,z+k[1],h,4,k[2],trim)
        plate(x-1,z+k[1],h,6,k[2],trim)
      else
        local start=z+k[1]
        plate(x-5,start+(h==4 and 0 or 1),h,10,2,trim)
        plate(x-5,start+(h==4 and 2 or 0),h,10,1,trim)
      end
    end
  end
  plate(x-5,z+4,4,10,2,trim)
  plate(x-8,z+4,5,8,2,trim)
  plate(x,z+4,5,8,2,trim)
  for _,a in ipairs({-8,6}) do plate(x+a,z+38,5,2,3,trim) end
  plate(x-6,z+38,5,12,2,trim)
  -- A wider track brings the tires right into the wheel openings.
  for h=4,5 do
    plate(x-4,z+10,h,8,2,trim)
    plate(x-3,z+33,h,6,2,trim)
  end
  wheel(x-6,z+10,4,"L",rim,48,1,hub)
  wheel(x+4,z+10,4,"R",rim,48,1,hub)
  wheel(x-5,z+33,4,"L",rim,48,1,hub)
  wheel(x+3,z+33,4,"R",rim,48,1,hub)
  brick(x-4,z+10,6,8,2,trim)
  brick(x-3,z+33,6,6,2,trim)
  for _,d in ipairs({14,22}) do
    for a=-4,2,2 do brick(x+a,z+d,6,2,8,trim) end
  end
  for _,k in ipairs({{3,3},{6,4},{12,2},{30,2},{35,3}}) do
    for _,a in ipairs({-5,-1,3}) do brick(x+a,z+k[1],6,2,k[2],trim) end
  end
  brick(x-4,z+38,6,8,2,trim)
  brick(x-5,z+32,6,2,1,trim)
  brick(x+3,z+32,6,2,1,trim)
  plate(x-5,z+3,9,10,1,trim)
  plate(x-5,z+4,9,10,6,trim)
  for _,d in ipairs({12,20}) do
    plate(x-5,z+d,9,4,8,trim)
    plate(x-1,z+d,9,6,8,trim)
  end
  plate(x-5,z+10,9,10,2,trim)
  plate(x-5,z+28,9,10,4,trim)
  plate(x-5,z+32,9,10,1,trim)
  plate(x-4,z+33,9,8,2,trim)
  plate(x-5,z+35,9,10,2,trim)
  plate(x-5,z+37,9,10,1,trim)
  for _,d in ipairs({4,28}) do
    for _,a in ipairs({-5,-1,3}) do
      local span = d==28 and 2 or 8
      brick(x+a,z+d,10,2,span,trim)
      brick(x+a,z+d,13,2,span,trim)
    end
  end
end

local function bumper(x,z,front,w,b,signal,details)
  local panelStyle=details=="911" and "printedValance" or "valance"
  -- Larger radius above a narrower recessed chin. Raised registration
  -- plates and undercuts expose the tire contact patches end-on.
  if front then
    for _,r in ipairs({-1,1}) do
      local a=r>0 and x+4 or x-8
      local q=r>0 and "R" or "F"
      local edge=r>0 and x+7 or x-8
      local strip=r>0 and x+5 or x-8
      local inboard=r>0 and x+4 or x-5
      plate(edge,z+38,6,1,3,w)
      brick(edge,z+38,7,1,2,w)
      brick(r>0 and x+5 or x-7,z+38,6,2,2,w)
      plate(r>0 and x+5 or x-7,z+38,9,2,2,w)
      plate(inboard,z+38,6,1,6,w)
      plate(inboard,z+38,7,1,4,w)
      plate(inboard,z+38,8,1,4,w)
      piece("curveWall4",a,z+40,7,w,q)
      piece("curveWall4",a,z+40,10,signal,q)
      piece("arcTile",a,z+40,13,w,q)
      brick(r>0 and x+5 or x-7,z+38,10,2,2,w)
      face(edge,z+38,10,r>0 and "R" or "L",w,"vent",b)
      brick(edge,z+39,10,1,1,w)
      plate(strip,z+38,13,3,2,w)
    end
    -- The same rolled trim works facing forward. A black air dam sits
    -- underneath the lighter lip, following the return into the wheel well.
    face(x-4,z+41,5,"F",w,panelStyle,72,w)
    plate(x-4,z+40,5,8,1,b)
    brick(x-4,z+40,6,8,1,w)
    plate(x-4,z+40,9,8,1,w)
    plate(x-4,z+38,4,8,4,b)
    for _,r in ipairs({-1,1}) do
      piece("round3",r>0 and x+4 or x-7,z+39,4,b,r>0 and "B" or "R")
    end
    plate(x-5,z+38,9,10,2,w)

    for _,a in ipairs({x-5,x+4}) do
      plate(a,z+40,9,1,2,w)
      brick(a,z+40,10,1,2,w)
      plate(a==x-5 and x-6 or a,z+40,13,2,2,w)
    end
    brick(x-4,z+40,10,8,2,b)
    brick(x-4,z+42,10,8,2,b)
    tile(x-4,z+43,13,8,1,w)
    tile(x-4,z+41,13,4,2,b)
    tile(x,z+41,13,4,2,b)
    plate(x-4,z+40,13,8,1,b)
  else
    for _,r in ipairs({-1,1}) do
      local a=r>0 and x+5 or x-8
      local q=r>0 and "B" or "L"
      local mid=r>0 and x+5 or x-7
      local edge=r>0 and x+7 or x-8
      local inner=r>0 and x+5 or x-6
      -- Continue the wall's radius into the painted lower lip.
      piece("curveWall3",a,z,7,w,q)
      if r<0 then face(inner,z+3,4,"B",b,"outlet",72,71) end
      plate(mid,z+4,6,2,2,w)
      brick(mid,z+3,7,2,3,w)
      plate(edge,z+2,6,1,4,w)
      brick(edge,z+3,7,1,3,w)
      piece("curveWall3",a,z,10,b,q)
      piece("outerRim",a,z,13,w,q)
      brick(a,z+3,10,3,2,w)
      brick(mid,z+5,10,2,1,w)
      face(r>0 and x+7 or x-8,z+5,10,r>0 and "R" or "L",w,"vent",b)
    end
    -- An eight-wide rolled panel between projecting bumper guards.
    for _,a in ipairs({x-5,x+4}) do
      face(a,z+1,8,"B",b,"bumperGuard",b)
      brick(a,z+2,6,1,1,w)
      plate(a,z+2,9,1,1,w)
      brick(a,z+2,10,1,1,w)
    end
    face(x-4,z+2,7,"B",w,panelStyle,72,w)
    plate(x-4,z+1,12,8,2,w)
    plate(x-4,z,13,8,2,w)
    plate(x-4,z+2,13,8,1,w)
    for _,a in ipairs({x-5,x+4}) do plate(a,z+1,13,1,2,b) end
    plate(x-4,z+2,6,8,1,w)
    tile(x-4,z+1,6,8,1,w)
    plate(x-4,z+2,5,8,1,w)
    for a=-4,2,2 do piece("undercurve",x+a,z+1,4,w,"B") end

  end
end

-- The two sweeps share the belt line but have different sections.
-- A high arch over the rear axle flows into the rounded light cluster.
local function rearWings(x,z,w,signal)
  for _,r in ipairs({-1,1}) do
    local dir=r>0 and "R" or "L"
    local a=r>0 and x+5 or x-8
    local row=r>0 and x+5 or x-7
    local edge=r>0 and x+7 or x-8
    local inset=r>0 and x+6 or x-7
    local outer=r>0 and x+6 or x-8
    local inner=r>0 and x+5 or x-6
    local corner=r>0 and "B" or "L"
    local rounded=r>0 and "L" or "F"
    plate(a,z+3,13,3,1,w)
    for y=14,16 do piece("round3",a,z+1,y,signal,rounded) end
    piece("shell",a,z+1,17,w,corner)
    brick(a,z+4,13,3,2,w)
    plate(row,z+4,16,2,4,w)
    plate(edge,z+4,16,1,4,w)
    brick(row,z+4,17,2,4,w)
    brick(edge,z+4,17,1,4,w)
    piece("bonnet",row,z+4,20,w,"B")
    plate(row,z+6,20,2,2,w)
    plate(row,z+7,21,2,1,w)
    piece("bow",edge,z+4,20,w,"B")
    plate(edge,z+6,20,1,1,w)
    piece("archCap",edge,z+7,20,w,dir)
    plate(row,z+8,16,2,8,w)
    plate(row,z+16,16,2,1,w)
    brick(row,z+8,17,2,8,w)
    brick(row,z+16,17,2,1,w)
    brick(edge,z+8,16,1,2,w)
    plate(edge,z+10,16,1,2,w)
    plate(edge,z+10,17,1,2,w)
    face(edge,z+10,18,dir,w,"archCurve",w)
    brick(edge,z+12,16,1,4,w)
    brick(edge,z+16,16,1,1,w)
    plate(edge,z+8,19,1,2,w)
    plate(edge,z+12,19,1,5,w)
    plate(edge,z+8,20,1,2,w)
    plate(edge,z+12,20,1,5,w)
    plate(row,z+8,20,2,6,w)
    plate(row,z+14,20,2,3,w)
    for d=8,14,2 do
      if d==10 then
        tile(inner,z+d,21,1,2,w)
        plate(inset,z+d,21,1,2,w)
      elseif d==12 then
        tile(inner,z+d,21,1,2,w)
        plate(outer,z+d,21,2,2,w)
      else plate(a,z+d,21,3,2,w) end
    end
    plate(a,z+16,21,3,1,w)
    plate(inset,z+8,22,1,6,w)
    plate(inset,z+14,22,1,3,w)
    for d=8,16 do
      if d==10 or d==11 then
        if d==10 then tile(outer,z+d,23,2,2,w) end
      else piece("curve",outer,z+d,22,w,dir) end
    end
    tile(inner,z+8,22,1,1,w)
  end
end

-- The rounded front section is continuous over the lamps.
local function frontWings(x,z,w,lamp)
  for _,r in ipairs({-1,1}) do
    local a=r>0 and x+5 or x-8
    local side=r>0 and "R" or "L"
    local row=r>0 and x+5 or x-7
    local edge=r>0 and x+7 or x-8
    local inner=r>0 and x+5 or x-6
    local mid=a+1
    plate(row,z+28,16,2,4,w)
    for d=32,34,2 do plate(a,z+d,16,3,2,w) end
    plate(row,z+36,16,2,3,w)
    brick(row,z+28,17,2,8,w)
    brick(row,z+36,17,2,3,w)
    face(edge,z+32,17,side,w,"archLip",w)
    brick(edge,z+28,16,1,4,w)
    brick(edge,z+36,16,1,3,w)
    plate(edge,z+28,19,1,4,w)
    plate(edge,z+36,19,1,3,w)
    plate(a,z+38,14,3,2,w)
    plate(a,z+38,15,3,1,w)

    face(a,z+39,15,"F",w,"rakedLens",lamp,71)
    for d=28,36,2 do piece("scoop",edge,z+d,20,w,side) end
    for d=30,36,2 do piece("scoop",inner,z+d,20,w,r>0 and "L" or "R") end

    plate(a,z+38,20,3,1,w)
    plate(a,z+38,21,3,1,w)
    for k=0,2 do
      piece("curve",a+k,z+38,21,w,"F")
    end
    for h=20,21 do plate(mid,z+28,h,1,10,w) end
    tile(mid,z+28,22,1,6,w)
    tile(mid,z+34,22,1,4,w)
  end
end

function coachTail(x,z,w,b,light,signal,details)
  bumper(x,z,false,w,b,signal,details)
  face(x-5,z+1,14,"B",light,details=="911" and "letteredBar" or "lampBar",light,36)
  rearWings(x,z,w,signal)
  brick(x-5,z+3,10,10,1,w)
  brick(x-5,z+3,13,10,1,w)
  plate(x-5,z+2,14,10,1,w)
  plate(x-5,z+2,15,10,1,w)
  plate(x-5,z+2,16,10,6,w)
  plate(x-5,z+8,16,10,4,w)
  plate(x-5,z+6,17,10,6,w)
end

function coachNose(x,z,w,b,lamp,signal,stripe,details)
  bumper(x,z,true,w,b,signal,details)
  frontWings(x,z,w,lamp)
  liftHood(x,z,w,b,stripe,nil,details)
end

-- Cross-braced moving lid. The two clips share a pin line one stud
-- ahead of the cowl. All five long curves have the same tangent here.
function liftHood(x,z,w,b,stripe,pitch,details)
  -- Recessed front luggage well, with a contrasting fitted case.
  for _,a in ipairs({-5,4}) do
    brick(x+a,z+30,10,1,8,b)
    plate(x+a,z+30,13,1,8,b)
    tile(x+a,z+30,14,1,8,b)
  end
  brick(x-5,z+38,10,10,1,b)
  brick(x-5,z+39,10,10,1,b)
  plate(x-5,z+38,13,10,2,b)
  for _,a in ipairs({-4,2}) do
    tile(x+a,z+30,10,2,6,b)
    tile(x+a,z+36,10,2,2,b)
  end
  for _,d in ipairs({30,36}) do tile(x-2,z+d,10,4,2,b) end
  plate(x-2,z+32,10,4,4,70)
  for _,a in ipairs({-2,1}) do
    piece("ridge",x+a,z+32,11,19,"B")
  end
  plate(x-1,z+32,11,2,4,70)
  tile(x-1,z+32,12,2,2,19)
  tile(x-1,z+34,12,2,1,19)
  piece("ingot",x-1,z+35,12,71,"B")
  plate(x-5,z+28,16,10,2,w)
  plate(x-3,z+29,17,6,1,b)
  tile(x-3,z+29,18,6,1,b)
  for _,a in ipairs({-5,3}) do tile(x+a,z+29,18,2,1,w) end
  panel(x-5,z+29,17,"C",w,pitch or -8,function()
    plate(0,0,0,4,6,w)
    plate(4,0,0,6,6,w)
    for d=0,4,2 do plate(0,d,1,10,2,w) end
    for d=0,2,2 do plate(0,d,2,10,2,w) end
    plate(0,4,2,10,1,w)
    for a=0,8,2 do
      local color=a==4 and stripe or w
      tile(a,0,3,2,4,color)
      local crest=a==4 and color==15 and details=="911"
      piece(crest and "crest911" or "sweep",a,4,1,color,"F")
    end
  end)
end

function coachDoors(x,z,w,b)
  -- Outer sills, belt line, wheel returns
  for _,r in ipairs({-1,1}) do
    local side=r>0 and x+7 or x-8
    local strip=r>0 and x+6 or x-8
    local dir=r>0 and "R" or "L"
    local inner=r>0 and x+6 or x-7
    local sill=r>0 and x+4 or x-8
    local bed=r>0 and x+4 or x-6
    for d=15,29 do piece("rocker",sill,z+d,4,w,dir) end
    for _,d in ipairs({15,21,27}) do
      brick(bed,z+d,6,2,d==27 and 3 or 6,w)
    end
    for h=7,8 do
      local shade=h==8 and b or w
      plate(strip,z+15,h,2,8,shade)
      plate(strip,z+23,h,2,4,shade)
      plate(strip,z+27,h,2,3,shade)
    end
    for _,d in ipairs({15,21,27}) do
      plate(side,z+d,9,1,d==27 and 3 or 6,w)
      plate(r>0 and x+5 or x-7,z+d,9,2,d==27 and 3 or 6,w)
    end
    for _,h in ipairs({10,13}) do
      if h==10 then
        face(side,z+15,h,dir,w,"strut",w)
        brick(inner,z+15,h,1,1,w)
        brick(strip,z+16,h,2,6,w)
        brick(strip,z+22,h,2,1,w)
      else
        brick(strip,z+15,h,2,8,w)
      end
      brick(strip,z+23,h,2,4,w)
      brick(strip,z+27,h,2,3,w)
    end
    brick(strip,z+17,16,2,8,w)
    brick(strip,z+25,16,2,3,w)
    plate(inner,z+17,19,1,8,w)
    plate(side,z+17,19,1,1,w)
    piece("handle",side,z+18,19,b,dir)
    plate(side,z+20,19,1,5,w)
    plate(strip,z+25,19,2,3,w)
    plate(strip,z+17,20,2,8,w)
    plate(strip,z+25,20,2,1,w)
    plate(strip,z+26,20,2,2,w)
    plate(strip,z+26,21,2,1,w)
    face(side,z+26,22,dir,w,"wingMirror",b)
    tile(side,z+26,25,1,1,w)
    for d=18,24,2 do piece("scoop",side,z+d,21,w,dir) end
    piece("archCap",side,z+17,21,w,dir)
    tile(inner,z+17,21,1,3,w)
    tile(inner,z+20,21,1,6,w)
    tile(inner,z+27,21,1,1,w)
    tile(inner,z+26,22,1,1,w)
  end
end

function rakedScreen(x,z,w,b,g,drive,low,sport,tall,loft,rake,study)
  brick(x-4,z+26,10,8,2,b)
  brick(x-4,z+26,13,8,2,b)
  plate(x-5,z+26,16,10,2,b)
  local steering=drive=="R" and x-4 or x+2
  if study then
    section("front glass")
  elseif sport then
    section("steering column")
    plate(steering,z+24,17,2,3,b)
    panel(steering,z+24,18,"H",b,65,function()
      piece("offset",0,0,0,b,"B")
      piece("steeringRim",0,0,1,72,"B")
    end)
    local far=drive=="R" and x+1 or x-5
    tile(x-1,z+26,17,2,1,72)
    tile(far,z+26,17,4,1,b)
    for _,d in ipairs({steering-1,steering+2}) do tile(d,z+26,17,1,1,b) end
    section("front glass")
  else
    local reach=low and 4 or 3
    plate(steering,z+27-reach,17,2,reach,b)
    piece("steering",steering,z+27-reach,18,b,"B")
    tile(drive=="R" and x-1 or x-5,z+26,17,6,1,b)
    tile(steering-1,z+26,17,1,1,b)
    tile(steering+2,z+26,17,1,1,b)
  end
  -- An elevated cowl sits on the dash crossbeam, clear of the lid hinge.
  if loft then brick(x-1,z+28,17,2,1,b)
  else plate(x-1,z+28,17,2,1,b) end
  panel(x-1,z+28,loft and 20 or 18,"H",b,rake or tall and 35 or sport and 44 or low and 42 or 35,function()
    plate(-5,0,0,12,1,b)
    piece("windscreen",-5,-1,1,g,"F")
    for _,a in ipairs({-6,7}) do
      if sport or not low then plate(a,-1,5,1,1,w) end
      plate(a,-1,6,1,1,w)
      brick(a,-1,7,1,1,w)
      brick(a,-1,10,1,1,w)
    end
    if low then
      if sport then
        if tall then
          local bar=(loft and 16 or 15)-(rake and rake~=35 and 1 or 0)
          for h=13,bar-1 do
            local n=h%2==1 and 8 or 6
            plate(-6,-1,h,n,1,b)
            plate(-6+n,-1,h,14-n,1,b)
          end
          if loft and rake==40 then
            for i=-6,6,2 do piece("cheese2",i,-1,bar,b,"B") end
          else
            tile(-6,-1,bar,6,1,b)
            tile(0,-1,bar,8,1,b)
          end
        else
          tile(-6,-1,13,8,1,b)
          tile(2,-1,13,6,1,b)
        end
      else
        plate(-6,-1,13,8,1,b)
        plate(2,-1,13,6,1,b)
        tile(-6,-1,14,6,1,w)
        tile(0,-1,14,8,1,w)
      end
      return
    end
    plate(-6,-1,13,8,1,w)
    plate(2,-1,13,6,1,w)
    plate(-6,-1,14,6,1,w)
    plate(0,-1,14,8,1,w)
    tile(-6,-1,15,1,1,w)
    tile(7,-1,15,1,1,w)
    plate(-5,-1,15,12,1,w)
    tile(-5,-1,16,6,1,w)
    tile(1,-1,16,6,1,w)
  end)
  for _,a in ipairs({-5,1}) do
    if loft then brick(x+a,z+28,17,4,1,b)
    else plate(x+a,z+28,17,4,1,b) end
    tile(x+a,z+28,loft and 20 or 18,4,1,b)
  end
end

function quarterLights(x,z,w,b,g,low,sport,passenger)
  local raised=passenger and passenger.hatch
  local sill=raised and 24 or low and 21 or 23
  local seal=low and b or w
  brick(x-5,z+8,18,10,2,w)
  if raised then brick(x-5,z+8,21,10,2,w) end
  if not low then
    plate(x-1,z+8,21,2,1,w)
    plate(x-1,z+8,22,2,1,w)
  end
  for _,a in ipairs({-5,1}) do
    if not low then plate(x+a,z+8,21,4,1,w) end
    tile(x+a,z+8,raised and 24 or low and 21 or 22,4,1,w)
  end
  local steep=passenger and (passenger.loft or passenger.tall and not raised)
  -- On a sloping liftgate carry the glass two studs farther aft. The
  -- raised lower frame connects it to the roof line without lengthening the floor.
  local extended=passenger and passenger.liftgate
  local pivot=z+(extended and 6 or 8)
  local tilt=extended and -65 or steep and -60 or sport and -73 or -70
  panel(x-1,pivot,sill,"H",w,tilt,function()
    plate(0,0,0,2,1,w)
    for _,a in ipairs({-5,4}) do piece("trimBack",a,0,0,w,"B") end
    for _,a in ipairs({-2,2}) do plate(a,0,0,2,1,w) end
    if extended then
      plate(-5,0,1,12,1,w)
      for u=-5,1,6 do brick(u,0,2,6,1,w) end
      plate(-5,0,5,12,1,b)
      piece("glazing",-4,0,6,g,"B")
      for _,a in ipairs({-5,6}) do
        for h=6,15,3 do brick(a,0,h,1,2,w) end
      end
      plate(-5,0,18,12,1,b)
      plate(-5,0,19,12,1,b)
      tile(-5,0,20,6,1,b)
      tile(1,0,20,6,1,b)
      return
    end
    plate(-5,0,1,12,1,seal)
    piece("glazing",-4,0,2,g,"B")
    for _,a in ipairs({-5,6}) do
      brick(a,0,2,1,2,w)
      brick(a,0,5,1,2,w)
      for h=8,11,3 do brick(a,0,h,1,passenger and passenger.loft and 2 or 1,w) end
      if not (passenger and passenger.loft) then
        piece("sideGlass",a,1,8,g,"R")
        if sport then plate(a,1,14,1,2,b) else plate(a,0,14,1,3,b) end
        tile(a,1,15,1,2,b)
      end
    end
    if steep then
      plate(-5,0,14,12,1,b)
      plate(-5,0,15,12,1,b)
      if passenger.loft then tile(-3,0,16,8,1,b)
      else
        tile(-5,0,16,6,1,b)
        tile(1,0,16,6,1,b)
      end
    elseif sport then
      for a=-3,3,2 do piece("cheese2",a,0,14,w,"F") end
      for _,a in ipairs({-5,5}) do
        plate(a,0,14,2,1,w)
        tile(a,0,15,2,1,w)
      end
    else
      plate(-4,0,14,10,1,seal)
      tile(-5,0,15,6,1,w)
      tile(1,0,15,6,1,w)
    end
  end)
  if passenger then return end
  -- Slim B posts carry the roof independently of the sloping glass.
  for _,a in ipairs({x-6,x+5}) do
    local post=a<x and a+1 or a-1
    if low then
      for y=10,19,3 do brick(post,z+15,y,1,1,b) end
      if sport then
        brick(post,z+15,22,1,2,b)
        plate(post,z+16,25,1,1,b)
        plate(post,z+16,26,1,1,b)
      else
        plate(post,z+16,22,1,1,b)
        brick(post,z+15,22,1,1,b)
        brick(post,z+16,23,1,1,b)
        plate(post,z+15,25,1,1,b)
        plate(post,z+15,26,1,2,b)
        plate(post,z+16,27,1,1,b)
      end
    else
      tile(a,z+9,22,1,1,w)
      tile(a,z+14,22,1,2,w)
      plate(math.min(post,a),z+16,22,2,1,b)
      for y=10,19,3 do brick(post,z+15,y,1,1,b) end
      plate(post,z+15,22,1,1,b)
      brick(post,z+15,23,1,2,b)
      brick(post,z+15,26,1,2,b)
      plate(post,z+16,29,1,1,w)
    end
  end
end

local function fastbackRoof(x,z,w,b)
  -- Tie both pillars together just under the roof. The outermost
  -- curves overhang the frame so the rear glass can tuck underneath.
  local tail=z+14
  for _,r in ipairs({-1,1}) do
    local a=x+(r>0 and 4 or -6)
    local foot=x+(r>0 and 2 or -6)
    local post=r>0 and a-1 or a+2
    brick(post,tail,24,1,2,b)
    plate(post,tail,27,1,1,b)
    plate(foot,tail+1,27,4,1,b)
    plate(a,tail+2,27,2,6,b)
    plate(foot,tail+8,27,4,1,b)
    plate(a,tail+1,28,2,8,w)
  end
  plate(x-4,tail,28,8,2,w)
  plate(x-4,tail+2,28,8,6,w)
  plate(x-4,tail+8,28,8,1,w)
  plate(x-6,tail+6,29,12,1,w)
  plate(x-6,tail+7,29,12,2,w)
  plate(x-6,tail+7,30,12,1,w)
  for i=-6,4,2 do piece("sweep",x+i,tail,29,w,"B") end
  -- Roll the leading edge one stud over the windshield.
  for i=-6,2,4 do piece("hood",x+i,tail+8,30,w,"F") end
end

function roofBow(x,z,w,low)
  local rear=z+(low and 14 or 15)
  local y=low and 28 or 30
  plate(x-6,rear+1,y,12,1,w)
  plate(x-6,rear+2,y,12,6,w)
  if low then
    -- A lip spans the last stud to the inclined windshield header.
    plate(x-6,rear+8,y,12,1,w)
    plate(x-6,rear+6,y+1,12,1,w)
    plate(x-6,rear+7,y+1,12,2,w)
    plate(x-6,rear+8,y+2,12,1,w)
    tile(x-6,rear+8,y+3,6,1,w)
    tile(x,rear+8,y+3,6,1,w)
  else
    plate(x-6,rear+6,y+1,12,2,w)
  end
  plate(x-6,rear+7,y+2,12,1,w)
  for a=-6,4,2 do piece("sweep",x+a,rear,y+1,w,"B") end
end

function roofHoop(x,z,w)
  plate(x-6,z+16,30,12,1,w)
  for a=-6,4,2 do
    piece("curve2",x+a,z+15,31,w,"B")
    plate(x+a,z+16,31,2,1,w)
  end
end

function bucketSeat(a,z,leather,bolster,low,sport)
  -- The seat squab and back use separate mounts. The padded flanks
  -- project a stud past the center and narrow below the head restraint.
  local edge=bolster==leather and (leather==19 and 484 or 19) or bolster
  local cushion=leather==28 and 19 or leather
  brick(a,z+18,10,2,6,leather)
  brick(a+2,z+18,10,2,6,leather)
  plate(a,z+20,13,4,4,cushion)
  if sport then
    piece("curve2",a+1,z+20,14,cushion,"F")
    tile(a+1,z+22,14,2,2,cushion)
  else tile(a+1,z+20,14,2,4,cushion) end
  for _,c in ipairs({a,a+3}) do
    piece("ridge",c,z+20,14,edge,"B")
  end
  panel(a+1,z+19,13,"H",leather,15,function()
    plate(-1,0,0,4,1,leather)
    if sport then
      brick(0,0,1,2,2,cushion)
      plate(0,0,4,2,2,edge)
      brick(0,0,5,2,1,cushion)
      piece("cheese2",0,1,5,cushion,"F")
      piece("bar",0,0,8,edge,"B")
      piece("scoop",0,0,9,cushion,"B")
    else
      brick(0,0,1,2,1,cushion)
      brick(0,0,4,2,1,cushion)
    end
    for _,c in ipairs({-1,2}) do
      brick(c,0,1,1,2,edge)
      if sport then plate(c,0,4,1,2,edge) else brick(c,0,4,1,2,edge) end
      piece("scoop",c,0,sport and 5 or 7,edge==28 and 19 or edge,c<0 and "L" or "R")
    end
    if sport then return end
    brick(0,0,7,2,1,cushion)
    if not low then
      piece("bar",0,0,10,leather,"B")
      plate(0,0,11,2,1,edge)
    end
    piece("curve2",0,0,low and 9 or 11,cushion,"F")
  end)
end

function sportSeats(x,z,leather,bolster,trim,low,sport)
  bucketSeat(x-5,z,leather,bolster,low,sport)
  bucketSeat(x+1,z,leather,bolster,low,sport)
  brick(x-1,z+18,10,2,8,trim)
  brick(x-1,z+18,13,2,8,bolster)
  tile(x-1,z+18,16,2,4,trim)
  piece("post",x,z+22,16,trim,"B")
  piece("dot",x,z+22,19,bolster,"B")
  tile(x-1,z+23,16,2,3,trim)
end

function deckVents(x,z,w,b,raised,details)
  for a=-5,3,2 do
    if a==-1 and details=="911" and w==15 then
      piece("turboBadge",x+a,z+1,17,w,"B")
      plate(x+a,z+2,17,2,1,w)
      plate(x+a,z+3,18,2,1,w)
      tile(x+a,z+3,19,2,2,w)
    else
      piece("bonnet",x+a,z+1,17,w,"B")
    end
  end
  plate(x-5,z+3,17,10,2,w)
  plate(x-5,z+4,18,10,1,w)
  brick(x-5,z+5,17,10,1,w)
  plate(x-5,z+5,20,10,1,w)
  brick(x-5,z+6,18,10,2,w)
  plate(x-5,z+4,21,10,4,w)
  if raised then
    plate(x-4,z+1,22,8,6,w)
    piece("round3",x-7,z+1,22,b,"F")
    piece("round3",x+4,z+1,22,b,"L")
    plate(x-5,z+4,22,1,3,w)
    plate(x+4,z+4,22,1,3,w)
    plate(x-5,z+7,22,10,1,w)
  else
    plate(x-5,z+2,22,10,6,w)
    tile(x-5,z+2,23,6,1,w)
    tile(x+1,z+2,23,4,1,w)
  end
  for _,a in ipairs({x-5,x+4}) do
    tile(a,z+3,23,1,2,w)
    tile(a,z+5,23,1,3,w)
  end
  for d=3,7 do
    for a=-4,2,2 do piece("grille",x+a,z+d,23,b,"B") end
  end
end

function deckWing(x,z,w,b,details)
  deckVents(x,z,w,b,true,details)
  -- Keep the rubber lip above the engine vents, on a narrower plinth.
  plate(x-5,z+1,23,10,2,w)
  plate(x-6,z+1,24,12,2,w)
  for _,r in ipairs({-1,1}) do
    local edge=r>0 and x+6 or x-7
    local inner=r>0 and x+5 or x-6
    plate(inner,z+1,23,1,4,w)
    plate(edge,z+2,23,1,3,b)
    plate(edge,z+2,24,1,3,b)
    plate(inner,z+3,24,1,2,w)
  end
  -- Thin lip turns forward around both corners of the vent.
  plate(x-6,z+1,25,12,1,b)
  plate(x-5,z+2,25,10,1,b)
  plate(x-5,z+1,26,10,2,b)
  tile(x-5,z+1,27,6,2,b)
  tile(x+1,z+1,27,4,2,b)
  for _,r in ipairs({-1,1}) do
    local a=r>0 and x+5 or x-7
    plate(r>0 and x+6 or x-7,z+2,25,1,3,b)
    tile(r>0 and x+5 or x-6,z+2,25,1,1,b)
    plate(r>0 and x+5 or x-6,z+3,25,1,2,b)
    piece("cornerPlate",a,z+1,26,b,r>0 and "L" or "F")
    piece("rim",a,z+1,27,b,r>0 and "B" or "L")
    piece("curve2",a,z+3,26,b,"F")
    plate(a,z+3,26,2,1,b)
  end
end

-- The mount coordinates travel with the chassis. The cabin can move
-- forward, leaving a longer rear deck and shortening the engine cover.
-- The rear bumper defines z, and each axle straddles two stud rows.
function roadFrame(x,z,span,w,b,rim,shift,trim,hub,passenger)
  shift=shift or 0
  assert(span>=23 and span<=28 and span%1==0,"Choose 23 to 28 studs between axles")
  assert(shift==0 or shift==1,"Cabin offset must be zero or one")
  local a,f=z+8,z+8+span
  local k=z-2+shift
  local c={x=x,z=z,a=a,f=f,k=k,w=w,b=b,sport=trim=="sport"}
  -- Cross the seams with long plates beneath the bearings.
  for _,p in ipairs({a,f}) do
    if passenger and passenger.diameter==56 then
      plate(x-4,p-3,3,8,8,b)
    else
      plate(x-6,p-3,3,6,8,b)
      plate(x,p-3,3,6,8,b)
    end
    for t=4,5 do plate(x-4,p-3,t,8,8,b) end
    if c.sport then
      -- Bring the sidewalls a half stud farther out below the flared wings.
      for _,r in ipairs({-1,1}) do
        local u=r>0 and x+4 or x-7
        local diameter=passenger and passenger.diameter or 48
        local y=diameter==56 and 4 or 6
        if diameter==56 then
          plate(r>0 and x+1 or x-7,p,2,6,2,b)
          plate(u,p,3,3,2,b)
        else
          plate(u,p,4,3,2,b)
          plate(u,p,5,3,2,b)
        end
        wheel(r>0 and x+6 or x-7,p,y,r>0 and "R" or "L",rim,diameter,0,hub)
      end
    else
      wheel(x-6,p,4,"L",rim,48,1,hub)
      wheel(x+4,p,4,"R",rim,48,1,hub)
    end
    for _,u in ipairs({-4,2}) do brick(x+u,p-3,6,2,8,b) end
  end
  local run=f-a-8
  local middle=run>=16 and 16 or 8
  for t=3,5 do plate(x-4,a+5,t,8,middle,b) end
  if run>middle then box(x-4,a+5+middle,3,8,run-middle,3,b) end
  -- Straddle the join between the one- or two-row filler bricks.
  local tie=f-(run>=19 and 6 or 5)
  for _,d in ipairs({a+5,k+22,tie}) do brick(x-4,d,6,8,2,b) end
  -- Two bulkheads, with outriggers to the bumper ends.
  for _,d in ipairs({z+2,f+5}) do
    if c.sport and d==z+2 then
      -- The rear rails end inboard of the curved bumper returns.
      plate(x-7,d,5,8,2,b)
      plate(x+1,d,5,6,2,b)
      plate(x-7,d+2,5,6,1,b)
      plate(x-1,d+2,5,8,1,b)
    else
      plate(x-6,d,4,12,2,b)
      plate(x-6,d+2,4,12,1,b)
      plate(x-9,d,5,12,2,b)
      plate(x+3,d,5,6,2,b)
      if d==f+5 then plate(x-6,d+2,5,12,1,b)
      else
        plate(x-9,d+2,5,10,1,b)
        plate(x+1,d+2,5,8,1,b)
      end
    end
    for _,u in ipairs({-5,3}) do brick(x+u,d,6,2,3,b) end
  end
  -- Upper skin ties the bulkheads across the wheel bearings.
  for _,d in ipairs({z+2,f}) do
    plate(x-5,d,9,4,8,b)
    plate(x-1,d,9,6,8,b)
  end
  for j=0,1 do
    local u=x-5+4*j
    local width=4+2*j
    plate(u,z+10,9,width,8,b)
    plate(u,z+18,9,width,8,b)
    box(u,z+26,9,width,f-z-26,1,b)
  end
  for _,u in ipairs({-5,3}) do
    for h=10,13,3 do brick(x+u,z+3,h,2,8,b) end
  end
  -- In a two-row layout the front bulkhead follows the windshield.
  if passenger then
    -- The parcel shelf can move independently of the dash and the second row.
    c.rearK=k-(passenger.tail=="taper" and 1 or 0)
    c.k=k+passenger.stretch
    c.passenger=passenger
    k=c.k
  end
  for h=10,13,3 do brick(x-5,k+28,h,10,2,b) end
  plate(x-5,k+28,16,10,2,w)
  return c
end

-- The rear glass sits on a narrow parcel shelf. The roof and seat
-- mounts stay in cabin coordinates regardless of the wheelbase.
function roadCabin(c,glass,seat,accent,roof,drive,seating)
  local x,z,k,w,b=c.x,c.z,c.rearK or c.k,c.w,c.b
  glass,seat,accent=glass or 47,seat or 0,accent or 72
  if c.sport and not c.study then section("bucket seats") end
  if seating then
    -- Leave the glass, steering column and structural posts in the shell.
    -- The designer controls the seats and console in the open floor area.
    seating(x,c.k,seat,accent,b)
  else
    if c.passenger then passengerSeats(c,seat,accent,drive)
    else sportSeats(x,k,seat,accent,b,true,c.sport) end
  end
  rakedScreen(x,c.k,w,b,glass,drive,true,c.sport,c.passenger and c.passenger.tall,c.passenger and c.passenger.loft,c.passenger and c.passenger.rake,c.study)
  if c.sport then section("rear glass and roof") end
  for _,d in ipairs({z+2,z+4,z+6,z+8}) do
    plate(x-5,d,16,10,2,w)
  end
  plate(x-5,z+10,16,10,1,b)
  box(x-5,k+7,17,10,z+4-k,1,b)
  local rise=c.passenger and c.passenger.hatch and 3 or 0
  box(x-5,k+9,18,10,3,3+rise,b)
  for a=-5,3,2 do tile(x+a,k+9,21+rise,2,3,b) end
  -- The large rear pane is available in clear even with a smoke windshield.
  quarterLights(x,k-1,w,b,glass==40 and 47 or glass,true,c.sport,c.passenger)
  if c.passenger then passengerRoof(c,roof or b)
  elseif c.sport then fastbackRoof(x,k,roof or w,b)
  else roofBow(x,k,roof or w,true) end
end

-- Address a strip by the distance of its inner edge from the seam.
local function stripAt(x,r)
  return function(u,n) return x+(r>0 and u or -u-(n or 1)) end
end

-- Use the same longitudinal curve for the fixed wings and the hinged lid.
-- A close-set cabin needs a shorter bow to leave room for the vents.
local function hoodBow(c)
  if (c.passenger and c.passenger.diameter==56) or c.f-c.k-29<5 then return "bonnet",4 end
  return "sweep",8
end

-- Support the wheel openings from the body rails, clear of the bearings.
function roadSides(c,mirror)
  local x,z,a,f,k,w,b=c.x,c.z,c.a,c.f,c.rearK or c.k,c.w,c.b
  local start,span=a+5,f-a-8
  local wide=c.passenger and c.passenger.diameter==56
  for _,r in ipairs({-1,1}) do
    local at=stripAt(x,r)
    local side=r>0 and "R" or "L"
    local edge,inner=at(8),at(5)
    local s=at(5,4)
    if c.sport then
      -- Wide inverted curves under a pair of rails form the lower sill.
      local n=span-span%2
      for j=start,start+n-1,2 do piece("undercurve",at(7,2),j,5,b,side) end
      if n<span then piece("undercurve1",at(7,2),start+n,5,b,side) end
      local rear=span>=18 and 10 or 8
      plate(at(6,2),start,6,2,rear,b)
      plate(at(6,2),start+rear,6,2,span-rear-span%2,b)
      if span%2==1 then plate(at(6,2),f-4,6,2,1,b) end
      box(at(5,2),start,7,2,span,3,b)
    else
      for j=start,f-4 do piece("rocker",s,j,4,b,side) end
      box(at(5,2),start,6,2,span,3,w)
    end

    -- A recessed pair of sideways panels creates the crease along the door.
    local n=c.sport and (span>=19 and 8 or span>=17 and 6 or 4) or span>=16 and 8 or 6
    local lo=start+math.floor((span-n-8)/2)
    local hi=lo+n+8
    if c.sport then
      plate(at(7,2),start,7,2,1,b)
      box(at(7,2),start,11,2,1,5,w)
      if lo>start+1 then box(at(7,2),start+1,7,2,lo-start-1,9,w) end
      if hi<f-5 then box(at(7,2),hi,7,2,f-5-hi,9,w) end
      plate(at(7,2),f-5,7,2,2,c.passenger and w or b)
      tile(edge,f-5,8,1,1,c.passenger and w or b)
      brick(at(7),f-5,8,1,1,b)
      if c.passenger then brick(at(7),f-5,11,1,1,w)
      else face(at(7),f-5,11,side,b,"vent",b) end
      box(at(7),f-5,14,1,1,2,b)
      box(at(7,2),f-4,11,2,1,5,w)
    else
      if lo>start then box(at(7,2),start,7,2,lo-start,9,w) end
      if hi<f-3 then box(at(7,2),hi,7,2,f-3-hi,9,w) end
    end

    -- Reposition the door joint without moving bearings or rocker rails.
    local fore=8
    if c.passenger and c.passenger.split=="rear" then n,fore=fore,n end
    plate(at(7),lo,7,1,n,b)
    plate(at(7),lo+n,7,1,fore,b)
    for _,d in ipairs({lo+n/2-1,lo+n+fore/2-1}) do brick(at(7),d,8,1,2,b) end
    tile(edge,lo,7,1,n,b)
    tile(edge,lo+n,7,1,fore,b)
    local function door(d,len)
      local p=1-len/2
      panel(at(7),d-p,11,side,w,0,function()
        plate(p,0,0,len,1,w)
        plate(p,1,0,len,2,w)
        local skin=c.passenger and c.passenger.doors
        if type(skin)=="function" then
          skin(p,len,side,d==lo,w,b)
          return
        elseif skin=="flush" then
          tile(p,0,1,4,2,w)
          tile(p+4,0,1,len-4,2,w)
          tile(p,2,1,len,1,w)
          return
        elseif skin=="crease" then
          tile(p,0,1,len,1,w)
          piece("hood",p,1,1,w,"B")
          piece(len==8 and "hood" or "curve2",p+4,1,1,w,"B")
          return
        end
        if skin=="scallop" or (not skin and c.passenger and c.passenger.sculpt) then
          if len==8 then piece("sweep",p,0,1,w,d==lo and side or (r>0 and "L" or "R"))
          else
            piece("bow2",p,0,1,w,"L")
            piece("bow2",p+3,0,1,w,"R")
          end
          tile(p,2,1,len,1,w)
          return
        end
        piece("hood",p,0,1,w,"F")
        if len>4 then piece(len==8 and "hood" or "curve2",p+4,0,1,w,"F") end
        tile(p,2,1,len,1,w)
      end)
    end
    door(lo,n)
    door(lo+n,fore)
    for h=7,13,3 do
      brick(at(5,2),z+3,h,2,2,w)
      brick(at(5,2),f+5,h,2,1,w)
    end
    plate(at(5,2),z+3,6,2,2,w)
    plate(at(5,2),f+5,6,2,1,w)
    local liner=c.passenger and c.passenger.crown and b or w
    for _,d in ipairs({z+5,f-3}) do
      for h=10,13,3 do brick(inner,d,h,1,8,liner) end
    end

    for _,d in ipairs({a,f}) do
      if c.sport then
        -- Two full-depth arches share the same beveled ends. The inner
        -- plate overlaps both the supporting rail and outer bridge.
        local endColor=c.passenger and c.passenger.flare or w
        if c.passenger and c.passenger.crown and endColor~=0 and endColor~=4 and endColor~=15 then endColor=0 end
        piece("inverted45",at(7,2),d-4,8,endColor,"F")
        piece("inverted45",at(7,2),d+4,8,endColor,"B")
        plate(at(5,2),d-3,16,2,8,liner)
        for u=7,8 do piece("raisedArch",at(u),d-3,11,liner,side) end
      else
        plate(s,d-3,16,4,8,w)
      end
      if wide then plate(edge,d-1,17,1,4,w) end
      face(edge,d-1,wide and 18 or 17,side,liner,c.sport and "wheelFlare" or "archLip",c.passenger and c.passenger.flare or w)
      brick(at(6,2),d-3,17,2,8,liner)
      brick(edge,d-3,17,1,2,w)
      brick(edge,d+3,17,1,2,w)
    end
    plate(s,z+2,16,4,1,w)
    plate(s,z+3,16,4,2,w)
    local rear=span>=18 and 10 or 8
    local front=span-rear-span%2
    plate(s,start,16,4,rear,w)
    if span%2==1 then plate(s,start+rear,16,4,1,w) end
    plate(s,f-3-front,16,4,front,w)
    plate(s,f+5,16,4,1,w)
    brick(at(6,2),z+2,17,2,3,w)
    brick(edge,z+2,17,1,3,w)
    brick(at(6,2),f+5,17,2,1,w)
    brick(edge,f+5,17,1,1,w)
    box(at(6,2),start,17,2,span,3,w)
    if c.passenger then
      local cursor=start
      for _,handle in ipairs({start+1,start+1+n}) do
        box(edge,cursor,17,1,handle-cursor,3,w)
        plate(edge,handle,17,1,2,w)
        plate(edge,handle,18,1,2,w)
        piece(c.passenger.flush and "ingot" or "handle",edge,handle,19,c.passenger.handle or b,side)
        cursor=handle+2
      end
      box(edge,cursor,17,1,f-3-cursor,3,w)
    else
      local handle=k+18
      brick(edge,start,17,1,handle-start,w)
      plate(edge,handle,17,1,2,w)
      plate(edge,handle,18,1,2,w)
      box(edge,handle+2,17,1,f-3-(handle+2),3,w)
      piece("handle",edge,handle,19,b,side)
    end
    box(inner,z+2,17,1,k+7-(z+2),3,w)
    plate(inner,k+7,17,1,8,b)
    if c.passenger and c.passenger.hatch then
      brick(inner,k+7,18,1,8,b)
      if c.passenger.loft then
        tile(inner,k+7,21,1,4,b)
        plate(inner,k+11,21,1,4,b)
        brick(inner,k+11,22,1,4,w)
        if c.passenger.liftgate then
          piece("slope",inner,k+11,25,w,"B")
          brick(inner,k+13,25,1,2,w)
          plate(inner,k+13,28,1,1,b)
          plate(inner,k+13,29,1,1,b)
        else piece("slope",inner,k+13,25,w,"B") end
        brick(inner,k+14,28,1,1,b)
        plate(inner,k+14,31,1,1,b)
        plate(inner,k+14,32,1,1,b)
      else tile(inner,k+7,21,1,8,b) end
    elseif c.sport then tile(inner,k+7,18,1,8,b)
    else
      plate(inner,k+7,18,1,8,b)
      tile(inner,k+7,19,1,8,b)
    end
    brick(inner,k+15,17,1,8,b)
    if c.passenger then box(inner,k+23,17,1,c.k-k,3,b) end
    local rearK=k
    local k=c.k
    brick(inner,k+23,17,1,1,b)
    if c.passenger and c.passenger.crown then
      tile(inner,k+26,17,1,2,b)
      brick(inner,k+24,17,1,2,b)
      if c.passenger.loft then
        brick(inner,k+24,20,1,1,b)
        tile(inner,k+25,20,1,1,b)
        brick(inner,k+24,23,1,1,b)
      else tile(inner,k+24,20,1,2,b) end
    else tile(inner,k+24,17,1,4,b) end
    tile(inner,k+28,17,1,1,w)
    box(inner,k+29,17,1,f+6-(k+29),3,w)
    -- Large 4 x 2 curves across the shoulder can bridge a wheel arch.
    local function arc(lo,hi)
      local d=lo
      while d+3<=hi do
        piece("hood",at(7,2),d,20,w,side)
        d=d+4
      end
      while d<=hi do
        local n=d<hi and 2 or 1
        plate(at(7),d,20,1,n,w)
        piece(n==2 and "curve2" or "curve",at(7,2),d,20,w,side)
        d=d+n
      end
    end
    local m=k+24
    -- Broader over the driven axle, tapering back into the belt line.
    local haunch=z+2
    local shoulder=at(6,2)
    if c.passenger and c.passenger.hatch then
      -- Carry the curved waist up over the rear axle into a high liftgate.
      for u=6,wide and 7 or 8 do brick(at(u),haunch,20,1,8,w) end
      if wide then
        box(edge,haunch,20,1,5,1,w)
        for h=21,22 do plate(edge,haunch,h,1,8,w) end
        plate(edge,haunch+8,21,1,2,w)
        piece("curve",edge,haunch+8,22,w,"F")
        plate(edge,haunch+9,20,1,3,w)
        tile(edge,haunch+10,21,1,2,w)
      end
      brick(shoulder,haunch+8,20,2,4,w)
      plate(shoulder,haunch,23,2,12,w)
      plate(shoulder,haunch+2,24,2,3,w)
      plate(shoulder,haunch+3,25,2,1,w)
      piece("bonnet",shoulder,haunch,24,w,"B")
      piece("sweep",shoulder,haunch+4,24,w,"F")
      for i=0,6,2 do piece("scoop",edge,haunch+i,23,w,side) end
      if not wide then piece("arc4",edge,haunch+8,20,w,"F") end
    else
      plate(shoulder,haunch,20,2,12,w)
      plate(shoulder,haunch+2,21,2,3,w)
      plate(shoulder,haunch+3,22,2,1,w)
      piece("bonnet",shoulder,haunch,21,w,"B")
      piece("sweep",shoulder,haunch+4,21,w,"F")
      if wide then
        box(edge,haunch,20,1,5,1,w)
        plate(edge,haunch+9,20,1,3,w)
      end
      for i=0,10,2 do piece("scoop",edge,haunch+i,wide and 21 or 20,w,side) end
    end
    arc(z+14,m-1)
    plate(at(7,2),m,20,2,2,w)
    if c.sport then
      face(edge,m,21,side,b,"aeroMirror",mirror or w,80)
    else
      plate(at(7,2),m,21,2,1,w)
      face(edge,m,22,side,b,"sportMirror",mirror or w,72)
      piece("quarter",edge,m,25,b,r>0 and "B" or "R")
    end
    tile(at(7),m,22,1,1,c.sport and b or w)
    tile(at(7,2),m+1,21,2,1,w)
    local cowl=k+29
    local shoulderEnd=c.sport and f-3 or f+6
    if c.sport then
      arc(m+2,f-6)
      plate(at(7,2),f-5,20,2,2,w)
      plate(at(7,2),f-4,21,2,1,w)
      piece("curve2",at(7,2),f-5,21,w,"B")
      if shoulderEnd>cowl then
        shoulderEnd=f-4
        plate(at(5,2),f-4,20,2,1,w)
        piece("cheese2",at(5,2),f-4,21,w,"B")
      end
      local bow,length=hoodBow(c)
      local startBow=f+6-length
      if length==4 then
        if wide then
          plate(at(5,2),f-3,20,2,4,w)
          plate(at(7),f-3,20,1,4,w)
          plate(edge,f-3,20,1,2,w)
        else plate(at(5,4),f-3,20,4,4,w) end
        plate(at(5,4),f-3,21,4,4,w)
        for u=5,7,2 do tile(at(u,2),f-3,22,2,4,w) end
      end
      if wide then plate(at(5,3),startBow-1,20,3,2,w)
      else plate(at(5,4),startBow-1,20,4,2,w) end
      plate(at(5,4),startBow+1,20,4,1,w)
      plate(at(5,4),startBow-1,21,4,2,w)
      tile(at(5,4),startBow-1,22,4,1,w)
      for u=5,7,2 do piece(bow,at(u,2),startBow,20,w,"F") end
    else arc(m+2,f+5) end
    local function cap(u,d,n)
      while n>0 do
        local len=n>=8 and 8 or n>=6 and 6 or math.min(n,4)
        plate(at(u),d,20,1,len,w)
        tile(at(u),d,21,1,len,w)
        d=d+len
        n=n-len
      end
    end
    if c.sport then
      if c.passenger and c.passenger.loft then
        cap(6,z+14,m-1-(z+14))
        plate(at(6),m-1,20,1,2,w)
        plate(at(6),m-1,21,1,2,w)
        piece("slope",at(6),m-1,22,w,"F")
      else cap(6,z+14,m+1-(z+14)) end
      tile(at(6),m+1,20,1,1,w)
      cap(6,m+2,shoulderEnd-(m+2))
    else cap(6,z+14,shoulderEnd-(z+14)) end
    cap(5,z+2,rearK+7-z-2)
    if c.passenger then
      box(inner,rearK+15,20,1,k-rearK+8,1,b)
      if c.passenger.glazed and c.passenger.tall then
        -- Carry a narrow strip of glazing between the shoulder and roof rail.
        local low=rearK+15
        box(inner,low,21,1,8,1,b)
        box(inner,low+8,21,1,k-rearK,1,b)
        local lift=c.passenger.loft and 3 or 0
        if lift>0 then
          -- Deep door sills share a rail under the front quarter light.
          plate(inner,k+23,20,1,1,w)
          plate(inner,k+23,21,1,1,w)
          brick(inner,low,22,1,8,w)
          box(inner,low+8,22,1,k-rearK+1,3,w)
        end
        for d=low,k+21,2 do
          local tint=d==low+6 and b or 40
          plate(inner,d,22+lift,1,2,b)
          plate(inner,d,23+lift,1,2,tint)
          if c.passenger.rake==40 and lift>0 and d==k+21 then
            brick(inner,d,27,1,2,40)
            tile(inner,d,30,1,2,b)
          else piece("sideGlass",inner,d,24+lift,tint,"R") end
        end
        if lift>0 then
          local odd=(k-rearK)%2
          brick(inner,k+23-odd,25,1,1+odd,b)
          if c.passenger.rake==40 then tile(inner,k+23-odd,28,1,1+odd,b)
          else
            plate(inner,k+23-odd,28,1,1+odd,b)
            plate(inner,k+23-odd,29,1,1+odd,b)
            tile(inner,k+23-odd,30,1,1+odd,b)
          end
        elseif (k-rearK)%2==1 then tile(inner,k+22,22,1,1,b) end
      else
        if c.passenger.tall then
          plate(inner,rearK+15,21,1,2,b)
          plate(inner,rearK+15,22,1,2,b)
          plate(inner,rearK+15,23,1,2,b)
          piece("sideGlass",inner,rearK+15,24,40,"R")
          tile(inner,rearK+17,21,1,6,b)
        else tile(inner,rearK+15,21,1,8,b) end
        if k-rearK==5 then
          tile(inner,rearK+23,21,1,3,b)
          tile(inner,rearK+26,21,1,2,b)
        else tile(inner,rearK+23,21,1,k-rearK,b) end
      end
    else
      plate(inner,k+15,20,1,8,b)
      tile(inner,k+15,21,1,8,b)
    end
    if not (c.passenger and c.passenger.loft) then tile(inner,k+23,20,1,1,b) end
    cap(5,cowl,shoulderEnd-cowl)
  end
end

-- The hinge is indexed to the windshield. The front lip is indexed to
-- the front axle. Vary the bridge between them without stretching parts.
function roadHood(c,vented,stripe,cover)
  local x,k,f,w,b=c.x,c.k,c.f,c.w,c.b
  local mount=k+29
  local spine=f-mount
  -- Radiator, twin engine banks and cross-braced intake.
  local length=spine>=5 and 6 or 4
  local motor=f+2-length
  local intake=cover or 72
  for _,a in ipairs({-5,4}) do
    local d=mount+1
    local n=spine+3
    while n>0 do
      local len=n>=8 and 8 or n>=6 and 6 or math.min(n,4)
      brick(x+a,d,10,1,len,b)
      tile(x+a,d,13,1,len,b)
      d=d+len
      n=n-len
    end
  end
  if c.passenger and c.passenger.electric then
    -- A shallow luggage bin with a rounded rim in place of cylinder banks.
    plate(x-4,motor,10,8,length,b)
    for _,u in ipairs({-4,3}) do
      brick(x+u,motor,11,1,length,b)
      tile(x+u,motor,14,1,length,72)
    end
    for _,d in ipairs({motor,motor+length-1}) do
      brick(x-3,d,11,6,1,b)
      tile(x-3,d,14,6,1,72)
    end
    for u=-3,1,2 do tile(x+u,motor+1,11,2,length-2,b) end
  else
    for _,a in ipairs({-4,2}) do
      brick(x+a,motor,10,2,length,b)
      for d=0,length-1 do piece("grille",x+a,motor+d,13,71,"F") end
    end
    plate(x-2,motor,10,4,length,72)
    for _,a in ipairs({-2,0}) do brick(x+a,motor,11,2,length,72) end
    for _,a in ipairs({-2,1}) do tile(x+a,motor,14,1,length,w) end
    piece("curve2",x-1,motor,14,intake,"B")
    if length==6 then tile(x-1,motor+2,14,2,2,intake) end
    piece("curve2",x-1,motor+length-2,14,intake,"F")
  end
  brick(x-4,f+3,10,8,2,b)
  for a=-4,2,2 do piece("grille",x+a,f+4,13,72,"F") end
  tile(x-4,f+3,13,8,1,b)
  plate(x-5,mount,17,10,1,w)
  local bow="sweep"
  if c.sport then
    -- Cover the slot between the clips with one smooth cowl. Its front
    -- row sits below the hinge axis so the rear edge of the lid clears it.
    tile(x-3,mount,18,6,2,b)
    local length
    bow,length=hoodBow(c)
    -- The two clip plates start two studs beyond the hinge mounts.
    -- Stop the closed lid at the fixed row above the lamps.
    spine=f+6-length-(mount+2)
  else
    plate(x-3,mount,18,6,1,b)
    plate(x-3,mount,19,6,1,b)
    tile(x-3,mount,20,6,1,b)
    for _,a in ipairs({-5,3}) do tile(x+a,mount,19,2,1,b) end
  end
  panel(x-5,mount,18,"C",w,c.sport and 0 or -5,function()
    -- Carry both clips on the same panel. The long molded bow at the
    -- nose straddles the cross ties and leaves the closing edge smooth.
    box(0,0,0,10,spine+2,1,w)
    for d=0,spine,2 do plate(0,d,1,10,2,w) end
    if spine%2==1 then plate(0,spine+1,1,10,1,w) end
    box(0,0,2,10,spine+1,1,w)
    for a=0,8,2 do
      local color=a==4 and stripe or w
      local vents=vented and (a==2 or a==6)
      -- Extend the outside pair over the clips. Keep the center of the
      -- cowl free for the windshield pivot as the lid rotates up.
      local overhang=c.sport and not (c.passenger and c.passenger.loft) and (a==0 or a==8)
      local row=overhang and -1 or 0
      local n=spine-row-(vents and 2 or 0)
      while n>0 do
        local m=n>=6 and 6 or n==5 and 3 or n
        tile(a,row,3,2,m,color)
        row=row+m
        n=n-m
      end
      if vents then
        for row=math.max(0,spine-2),spine-1 do piece("grille",a,row,3,b,"F") end
      end
      piece(bow,a,spine,1,color,"F")
    end
  end)
end

-- The ten-wide intake tapers to six studs at the splitter.
-- A pair of horizontal jumpers centres an odd-width grille emblem.
local function radiator(c,badge,grille)
  local x,f,w,b=c.x,c.f,c.w,c.b
  brick(x-5,f+5,10,10,2,b)
  if not c.sport then tile(x-4,f+5,13,8,1,b) end
  brick(x-4,f+7,10,8,1,b)
  for h=13,14 do plate(x-4,f+7,h,8,1,b) end
  if c.sport then
    brick(x-5,f+5,13,10,2,b)
    brick(x-4,f+7,15,8,2,b)
    -- Both the fixed nose and the lid rest on this crossmember. The
    -- rear row is smooth so the lid lifts without pulling on any studs.
    brick(x-5,f+5,16,10,2,b)
    tile(x-5,f+5,19,6,1,b)
    tile(x+1,f+5,19,4,1,b)
    for u=-7,5,2 do piece("bow2",x+u,f+6,18,w,"F") end
  else
    tile(x-4,f+7,15,4,2,b)
    tile(x,f+7,15,4,2,b)
  end
  for _,u in ipairs({-4,1}) do
    brick(x+u,f+8,10,3,1,b)
    plate(x+u,f+8,13,3,1,b)
    plate(x+u,f+8,14,3,1,b)
  end
  panel(x-1,f+8,10,"F",b,0,function()
    if c.sport then
      plate(-4,-1,0,10,2,c.passenger and w or b)
      if not grille and not c.passenger then
        for i=-4,4,2 do piece("grille",i,-1,1,b,"F") end
      end
    else plate(-4,0,0,10,1,b) end
    plate(-4,1,0,10,2,c.passenger and w or b)
    -- Let a designer draw directly on the fixed stud field. Keep the
    -- back plates and the hood's landing at the same verified positions.
    if c.passenger and not grille then
      for i=-4,4,2 do
        piece("curve2",i,-1,1,w,"B")
        tile(i,1,1,2,1,w)
        tile(i,2,1,2,1,(i==-4 or i==4) and w or b)
      end
      return
    end
    if grille then
      grille(w,b,c.sport and -1 or 0)
      return
    end
    for _,i in ipairs({-4,5}) do tile(i,2,1,1,1,w) end
    for _,i in ipairs({-4,-2,0,2,4}) do piece("grille",i,0,1,b,"F") end
    piece("quarter",-4,1,1,w,"B")
    piece("quarter",5,1,1,w,"L")
    piece("quarter",-3,2,1,w,"B")
    piece("quarter",4,2,1,w,"L")
    for _,i in ipairs({-3,3}) do piece("grille",i,1,1,b,"F") end
    for _,i in ipairs({-2,3}) do tile(i,2,1,1,1,b) end
    for _,i in ipairs({-1,1}) do
      piece("grille",i,2,1,b,"F")
      if badge~="pony" then piece("grille",i,1,1,b,"F") end
    end
    if badge=="pony" then piece("grilleBadge",-1,1,1,b,"F") end
  end)
end

-- Rotating mounts allow the daytime lights to rake up toward the wings.
local function brow(c,r,lens,angle,lamps)
  local x,f,w,b=c.x,c.f,c.w,c.b
  local u=r>0 and x+6 or x-8
  panel(u,f+6,12,"F",b,-angle*r,function()
    plate(-1,0,0,4,2,b)
    plate(-1,0,1,4,2,c.passenger and w or b)
    if lamps then
      lamps(r,w,b,lens)
      return
    end
    if c.passenger then
      tile(-1,0,2,4,1,lens)
      tile(-1,1,2,4,1,w)
      return
    end
    tile(-1,1,2,4,1,w)
    piece("dot",r>0 and -1 or 2,0,2,71,"F")
    piece("grille",0,0,2,15,"F")
    piece("quarter",r>0 and 2 or -1,0,2,lens,r>0 and "B" or "L")
  end)
end

function roadNose(c,lens,angle,badge,grille,lamps)
  -- Older scripts requested 12 degrees. The plate corner at that pitch
  -- clips the inner 1x1 tile, so limit this mounting to 10 degrees.
  if angle==12 or angle==nil then angle=10 end
  assert(angle==8 or angle==10,"Choose a lamp angle of 8 or 10 degrees")
  local x,f,w,b=c.x,c.f,c.w,c.b
  radiator(c,badge,grille)
  plate(x-6,f+8,4,12,2,b)
  plate(x-6,f+8,5,12,2,b)

  tile(x-4,f+9,6,8,1,b)
  brick(x-4,f+8,6,8,1,b)
  plate(x-4,f+8,9,8,1,b)
  for _,r in ipairs({-1,1}) do
    local at=stripAt(x,r)
    local side=r>0 and "R" or "L"
    local a=at(6,3)
    piece("round3",a,f+7,4,b,r>0 and "B" or "R")
    piece("round3",a,f+7,5,b,r>0 and "B" or "R")
    if c.sport then
      box(at(7,2),f+5,6,2,1,2,w)
      box(at(7,2),f+5,11,2,1,5,w)
    else
      box(at(7,2),f+5,6,2,1,10,w)
    end
    box(at(5,4),f+6,7,4,1,5,w)
    plate(at(5,4),f+6,6,4,2,w)
    brick(at(4,2),f+8,6,2,1,w)
    plate(at(4,2),f+8,9,2,1,w)
    tile(at(4,2),f+9,6,2,1,w)
    plate(at(6,2),f+8,6,2,2,w)
    plate(at(8),f+8,6,1,1,w)
    piece("round3",a,f+7,7,c.sport and not c.passenger and b or w,r>0 and "B" or "R")
    piece("shell",a,f+7,8,c.passenger and w or b,r>0 and "R" or "F")
    brick(at(4),f+8,10,1,1,w)
    tile(at(4),f+8,13,1,1,w)
    brick(at(5),f+7,7,1,1,w)
    tile(at(5),f+7,10,1,2,w)
    if not c.sport then face(at(8),f+5,9,side,w,"vent",b) end
    brow(c,r,lens or 47,angle,lamps)
    brick(at(5),f+6,12,1,1,w)
    brick(at(8),f+6,12,1,1,w)
    for _,u in ipairs({5,8}) do box(at(u),f+6,15,1,1,2,w) end
    plate(at(5,4),f+6,17,4,1,w)
    if c.sport then
      plate(at(5,4),f+6,18,4,1,w)
      plate(at(7,2),f+6,19,2,1,w)
      piece(r>0 and "bevelRight" or "bevelLeft",at(7,2),f+6,18,w,"F")
    else
      plate(at(5,4),f+6,18,4,2,w)
      plate(at(5,4),f+6,19,4,1,w)
      for u=5,7,2 do piece("bow2",at(u,2),f+6,19,w,"F") end
    end
  end
end

-- Independent rear treatment with a shallow lip above the lights.
function roadTail(c,style,stop,badge,lip,lamps)
  style,stop=style or "triple",stop or 36
  assert(style=="triple" or style=="band","Choose triple or band for the rear lights")
  local x,z,k,w,b=c.x,c.z,c.rearK or c.k,c.w,c.b
  -- The diffuser can also take plain corners for electric cars. The tail lights mount on
  -- a separate crossbeam so the deck carries no bumper loads.
  if c.sport then
    -- Hang a short diffuser below the plate. Each shell curves up at
    -- the rear, leaving both pairs of exhaust tips unobstructed.
    for a=-4,2,2 do piece("undercurve",x+a,z,5,b,"B") end
    plate(x-4,z+1,6,8,1,b)
    tile(x-4,z,7,8,1,b)
  else
    plate(x-4,z+1,3,8,2,b)
    for _,u in ipairs({-4,2}) do brick(x+u,z+1,4,2,1,b) end
    face(x-2,z+1,4,"B",b,"plaque",b)
  end
  plate(x-4,z+1,7,8,1,b)
  box(x-4,z+1,8,8,1,5,w)
  panel(x-1,z+1,8,"B",w,0,function()
    plate(-3,0,0,8,2,w)
    if c.passenger and c.passenger.valance then
      c.passenger.valance(w,b)
      return
    end
    if badge=="pony" then piece("nyPlate",-1,0,1,191,"F")
    else tile(-1,0,1,4,2,71) end
    for _,d in ipairs({-3,3}) do
      tile(d,0,1,2,1,w)
      piece("grille",d,1,1,b,"F")
    end
  end)
  plate(x-4,z+1,13,8,1,w)
  for _,r in ipairs({-1,1}) do
    local at=stripAt(x,r)
    if c.passenger and c.passenger.electric then
      brick(at(5,2),z+2,6,2,1,b)
    else
      for _,u in ipairs({5,6}) do face(at(u),z+2,6,"B",b,"outlet",72,71) end
    end
    brick(at(4),z+1,6,1,1,b)
    plate(at(4),z+1,9,1,1,w)
    if c.sport then
      local side=r>0 and "R" or "L"
      piece("undercurve1",at(7,2),z+2,7,w,side)
      piece("undercurve1",at(7,2),z+3,7,w,side)
      piece("undercurve1",at(7,2),z+4,6,w,side)
      plate(at(7),z+4,7,1,1,w)
      plate(at(7),z+2,8,1,2,w)
      box(at(7,2),z+3,9,2,1,2,w)
      box(at(7,2),z+3,11,2,2,5,w)
    else
      box(at(7,2),z+3,6,2,2,10,w)
      plate(at(4,4),z+1,3,4,4,b)
      tile(at(4,4),z+1,4,4,1,b)
      plate(at(6,2),z+2,4,2,2,b)
      brick(at(8),z+2,6,1,1,b)
    end
    plate(at(5,3),z+1,9,3,2,w)
    plate(at(4,4),z+1,10,4,1,w)
    box(at(5,3),z+2,10,3,1,6,w)
    box(at(8),z+2,9,1,1,7,w)
    for u=4,6,2 do piece("undercurve",at(u,2),z-1,9,w,"B") end
    plate(at(4,4),z,10,4,1,w)
    plate(at(4,4),z-1,11,4,2,w)
    plate(at(4,4),z,12,4,2,w)
    plate(at(4,4),z+1,11,4,1,w)
    plate(at(4,4),z+1,13,4,1,w)
    for u=4,6,2 do piece("curve2",at(u,2),z-1,12,w,"B") end
    brick(at(4,4),z+1,14,4,1,b)
    plate(at(4,4),z+1,17,4,1,w)
    plate(at(4,4),z+1,18,4,1,w)
  end
  box(x-5,z+2,10,10,1,6,w)
  box(x-4,z+1,14,8,1,5,b)
  panel(x-1,z+1,14,"B",b,0,function()
    plate(-7,0,0,8,2,b)
    plate(1,0,0,8,2,b)
    if lamps then lamps(w,b,stop) return end
    for _,r in ipairs({-1,1}) do
      for i=1,7 do
        local col=r>0 and 1+i or -i
        if style=="triple" and i>=3 and i%2==1 then
          plate(col,0,1,1,1,4)
          piece("curve",col,0,1,stop,"F")
        elseif style=="band" and i>=2 then
          tile(col,0,1,1,1,stop)
          tile(col,1,1,1,1,b)
        else tile(col,0,1,1,2,b) end
      end
    end
    if badge=="pony" then piece("deckBadge",0,0,1,b,"F")
    else tile(0,0,1,2,1,b) end
    tile(0,1,1,2,1,b)
  end)
  -- A full-width shelf transitions from the bumper panel to the glass.
  local d=k+7-z-2
  box(x-5,z+2,17,10,d,4,w)
  plate(x-8,z+1,19,8,1,w)
  plate(x,z+1,19,8,1,w)
  for _,u in ipairs({-8,0}) do plate(x+u,z,20,8,2,w) end
  local h=c.passenger and c.passenger.hatch and 3 or 0
  if h>0 then
    brick(x-5,z+2,21,10,2,w)
    if d>2 then box(x-5,z+4,21,10,1,3,w) end
    for _,u in ipairs({-8,0}) do brick(x+u,z,21,8,2,w) end
  end
  if c.passenger and c.passenger.liftgate then
    for _,a in ipairs({-5,1}) do tile(x+a,z+2,24,4,1,w) end
  else
    for u=-5,3,2 do tile(x+u,z+2,21+h,2,d-1,w) end
    plate(x-5,z+d+1,21+h,10,1,w)
    for i=-5,3,2 do piece("cheese2",x+i,z+d+1,22+h,w,"B") end
  end
  if c.passenger and c.passenger.rearCap then
    c.passenger.rearCap(x-8,z,21+h,w,lip or w)
    return
  end
  if c.passenger and c.passenger.tail=="taper" then
    -- A continuous lip joins the rear lamp face to the shortened shelf.
    for _,u in ipairs({-8,0}) do plate(x+u,z,21+h,8,2,w) end
    for u=-8,4,4 do piece("hood",x+u,z,22+h,w,"B") end
    return
  end
  local rail=lip or (badge=="pony" and b or w)
  for _,u in ipairs({-8,0}) do plate(x+u,c.passenger and z+1 or z,21+h,8,1,rail) end
  for u=-8,6,2 do
    piece("curve2",x+u,z,21+h,rail,c.passenger and "B" or "F")
  end
end

-- Two-row cars reuse the axle carrier, door hardpoints and hinged lid.
-- Anchor the rear glass to the parcel shelf. Move only the front bulkhead.
function passengerFrame(x,z,span,w,b,rim,opts)
  local supplied=opts or {}
  opts={}
  for name,value in pairs(supplied) do opts[name]=value end
  assert(span==26 or span==27 or span==28,"Passenger wheelbase is 26, 27 or 28 studs")
  if opts.crown then
    assert(not (opts.loft and opts.tail=="shelf"),"The low shelf needs loft=false")
    assert(not opts.seats or opts.seats=="bucket" or opts.seats=="touring" or opts.seats=="lounge","Choose bucket, touring or lounge")
    assert(not opts.doors or type(opts.doors)=="function" or opts.doors=="flush" or opts.doors=="wrap" or opts.doors=="crease" or opts.doors=="scallop","Choose flush, wrap, crease, scallop or a door function")
    assert(not opts.split or opts.split=="front" or opts.split=="rear","Choose front or rear for the long door")
    assert(opts.crown=="arc" or opts.crown=="sweep" or opts.crown=="panorama","Choose arc, sweep or panorama")
    opts.tall=true
    opts.glazed=true
    opts.hatch=opts.tail~="shelf"
  end
  opts.liftgate=opts.crown and opts.tail=="taper" and opts.loft
  if opts.tail=="taper" then opts.hatch=true opts.glazed=true end
  assert(not opts.tail or opts.tail=="taper" or opts.tail=="lip" or opts.tail=="shelf","Choose taper, lip or shelf")
  assert(not opts.rake or opts.rake==30 or opts.rake==35 or opts.rake==40,"Windshield rake is 30, 35 or 40 degrees")
  if opts.rake then opts.tall=true end
  if opts.diameter==56 then
    opts.hub=opts.hub or 56908
    assert(opts.hub==56908 or opts.hub==41896,"56 mm tires need rim 56908 or 41896")
  else assert(not opts.diameter or opts.diameter==48,"Choose a 48 or 56 mm wheel") end
  if opts.loft then opts.hatch=true opts.glazed=true end
  if opts.hatch then opts.tall=true end
  opts.stretch=opts.stretch or (span-22)
  assert(opts.stretch>=4 and opts.stretch<=span-22 and opts.stretch%1==0,"Cabin stretch must be 4 through wheelbase minus 22")
  opts.flare=opts.flare or (w==72 and 0 or w)
  return roadFrame(x,z,span,w,b,rim,0,"sport",opts.hub,opts)
end

function passengerSeats(c,seat,bolster,drive)
  local x,k,b=c.x,c.k,c.b
  section("rear bench")
  -- Keep the outboard posts clear of the cushions.
  local row=c.z+12
  for _,a in ipairs({x-4,x}) do
    for _,u in ipairs({a,a+2}) do brick(u,row,10,2,6,seat) end
    plate(a,row,13,4,4,seat)
    plate(a,row+4,13,4,2,seat)
    for _,u in ipairs({a,a+2}) do
      piece("curve2",u,row+4,14,seat,"F")
      tile(u,row+2,14,2,2,seat)
    end
    brick(a,row,14,4,2,seat)
    brick(a,row,17,4,2,seat)
    piece("curve",a,row,20,bolster,"F")
    piece("curve",a+3,row,20,bolster,"F")
    brick(a+1,row,20,2,1,seat)
    tile(a+1,row+1,20,2,1,seat)
    piece("curve2",a+1,row,23,seat,"B")
  end
  section("front seats")
  for _,a in ipairs({x-5,x+1}) do
    if c.passenger.seats=="lounge" then
      -- Integrated head restraint and shell, no reclining hinge.
      brick(a,k+18,10,2,6,seat)
      brick(a+2,k+18,10,2,6,seat)
      plate(a,k+20,13,4,4,seat)
      piece("seatCurve",a,k+22,14,seat,"F")
      tile(a,k+20,14,4,2,seat)
      for h=13,19,3 do brick(a,k+18,h,4,2,seat) end
      piece("curve",a,k+18,22,bolster,"F")
      piece("curve",a+3,k+18,22,bolster,"F")
      brick(a+1,k+18,22,2,2,seat)
      piece("curve2",a+1,k+18,25,seat,"F")
    else bucketSeat(a,k,seat,bolster,true,c.passenger.seats~="touring") end
  end
  brick(x-1,k+18,10,2,8,b)
  brick(x-1,k+18,13,2,8,bolster)
  piece("bonnet",x-1,k+18,16,b,"B")
  for _,a in ipairs({x-1,x}) do piece("dot",a,k+22,16,b,"B") end
  plate(x-1,k+23,16,2,3,b)
  tile(x-1,k+25,17,2,1,b)
  if c.passenger.display then
    panel(x-1,k+23,17,"H",b,15,function()
      plate(0,0,0,2,1,b)
      brick(0,0,1,2,1,b)
      if c.passenger.display=="wide" then
        plate(drive=="R" and 0 or -1,0,4,3,1,b)
        tile(drive=="R" and 0 or -1,0,5,3,1,72)
      else tile(0,0,4,2,1,72) end
    end)
  else tile(x-1,k+23,17,2,2,b) end
end

function passengerRoof(c,roof)
  local x,k,w,b=c.x,c.rearK,c.w,c.b
  local rise=c.passenger.loft and 6 or c.passenger.tall and 3 or 0
  local tail=k+14
  local length=c.k-c.rearK
  local y=28+rise
  section("door pillars and roof rails")
  for _,r in ipairs({-1,1}) do
    local post=r>0 and x+4 or x-5
    local rail=r>0 and x+4 or x-6
    local at=k+20-(c.passenger.seats=="touring" and c.passenger.stretch==4 and 1 or 0)
    for h=10,19,3 do brick(post,at,h,1,2,b) end
    brick(post,at,22,1,2,b)
    for h=25,y-6,3 do brick(post,at,h,1,2,b) end
    plate(post,at,y-3,1,2,b)
    plate(post,at,y-2,1,2,b)
    local overlap=c.passenger.loft and 1 or 0
    plate(rail,tail+1-overlap,y-1,2,8,b)
    box(rail,tail+9-overlap,y-1,2,length+overlap,1,b)
    plate(rail,tail+1,y,2,8,w)
    box(rail,tail+9,y,2,length,1,w)
  end
  for _,u in ipairs({-4,0}) do
    plate(x+u,tail+(rise>0 and 1 or 0),y,4,8,b)
    if rise>0 then box(x+u,tail+9,y,4,3,1,b) else plate(x+u,tail+8,y,4,4,b) end
    box(x+u,tail+12,y,4,length-3,1,b)
  end
  if c.passenger.roofSkin then
    -- Bridge the center plates to both rails before exposing the drawing area.
    -- A custom surface may run entirely parallel to the rails.
    local depth=8+length
    for offset=1,depth-1,2 do plate(x-6,tail+offset,y+1,12,2,b) end
    if depth%2==1 then plate(x-6,tail+depth,y+1,12,1,b) end
    c.passenger.roofSkin(x-6,tail+1,y+2,depth,w,roof)
    return
  end
  if c.passenger.crown=="arc" then
    -- A six-stud rear bow and an eight-stud forward sweep meet at the
    -- high point. Vary the span between them without stretching the glass.
    local nose=tail+length+2
    for d=tail+6,nose+6 do plate(x-6,d,y+1,12,1,b) end
    plate(x-6,nose,y+2,12,2,b)
    plate(x-6,nose,y+3,12,1,b)
    for i=-6,4,2 do
      local color=(i==-6 or i==4) and w or roof
      piece("airfoil",x+i,tail,y+1,color,"B")
      piece("sweep",x+i,nose,y+2,color,"F")
      if length>4 then box(x+i,tail+6,y+2,2,length-4,2,color) end
      if length==7 then
        tile(x+i,tail+4,y+4,2,3,color)
        tile(x+i,tail+7,y+4,2,2,color)
      else tile(x+i,tail+4,y+4,2,length-2,color) end
    end
    return
  end
  plate(x-6,tail+6,y+1,12,1,b)
  plate(x-6,tail+7,y+1,12,2,b)
  plate(x-6,tail+7,y+2,12,1,b)
  for i=-6,4,2 do
    local color=c.passenger.crown=="panorama" and roof or (i==-6 or i==4) and w or roof
    piece("sweep",x+i,tail,y+1,color,"B")
    box(x+i,tail+9,y+1,2,length-1,1,b)
    box(x+i,tail+8,y+2,2,length,1,color)
    if length%2==1 then
      tile(x+i,tail+8,y+3,2,3,color)
      tile(x+i,tail+11,y+3,2,length-3,color)
    else tile(x+i,tail+8,y+3,2,length,color) end
  end
  plate(x-6,tail+8+length,y+1,12,1,b)

  for i=-6,2,4 do piece("hood",x+i,tail+8+length,y+2,roof,"F") end
end
