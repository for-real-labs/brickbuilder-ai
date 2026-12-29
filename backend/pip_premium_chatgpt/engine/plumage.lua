-- Narrow roots leave open space between adjacent vanes. A pair of large
-- wing plates spans the seam between the root and the rounded tip.
function vane(x,z,y,angle,base,blade,rim,accent,heart,leaf)
  panel(x,z,y,"F",base,angle,function()
    plate(0,-6,0,2,8,base)
    plate(0,-14,0,2,8,blade)
    piece("wingLeft",-2,-12,1,blade,"F")
    piece("wingRight",1,-12,1,blade,"F")
    piece("roundEnd",-2,-14,1,leaf,"B")
    rosette(-1,-14,2,rim,accent,heart,297)
    for _,u in ipairs({-1,2}) do
      for _,v in ipairs({-9,-6}) do
        piece("trefoil",u,v,2,leaf,u==-1 and "L" or "B")
        piece("flower",u,v,3,base)
      end
    end
    piece("bonnet",0,-4,2,288,"B")
  end)
end

-- The rear spar leaves a two-stud channel at the top. Each pair shares
-- two 1x1x1 2/3 side-stud bricks at each end to accept a bearing.
function spread(x,z,y,base,blade,rim,accent,heart,leaf)
  section("Open spar")
  plate(x-4,z,y-1,8,1,base)
  for _,h in ipairs({5,6,12,13}) do plate(x-6,z,y+h,12,1,base) end
  for _,h in ipairs({14,15}) do plate(x-4,z,y+h,8,1,base) end
  for _,r in ipairs({{4,19},{1,21}}) do
    piece("curve",x+r[1],z,y+r[2],base,"R")
    piece("curve",x-r[1]-2,z,y+r[2],base,"L")
  end
  piece("curve",x-1,z,y+16,blade,"L")
  local pivot={
    {2,16,8}, {5,14,32}, {5,7,61}, {3,0,90}
  }
  for i,row in ipairs(pivot) do
    local offset,h,tilt=table.unpack(row)
    for _,sign in ipairs({-1,1}) do
      section("Vane "..(sign>0 and "R" or "L")..i)
      vane(x+offset*sign-1,z,y+h,tilt*sign,base,blade,rim,accent,heart,leaf)
    end
  end
end

-- Rounded toe pad and opposed, curved claws on open side studs.
function talons(x,z,y,color,tip)
  technique("display-talons")
  piece("pad",x,z,y,color,"R")
  face(x,z+1,y+1,"F",color,"claw",color,tip)
  face(x,z,y+1,"B",color,"claw",color,tip)
  for i=0,1 do
    piece("post",x,z+i,y+4,color)
    piece("cone",x,z+i,y+7,color)
  end
  return y+10
end

-- Four large quarter-domes form a compact, convex wing.
function covert(x,z,y,side,base,cover,edge)
  panel(x,z,y,side,base,0,function()
    plate(-1,-1,0,4,4,base)
    for _,p in ipairs({{-2,-2,"F","L"},{1,-2,"L","B"},
                        {-2,1,"R","F"},{1,1,"B","R"}}) do
      piece("round3",p[1],p[2],1,edge,p[3])
      piece("shell",p[1],p[2],2,cover,p[4])
    end
  end)
end

-- Center a one-stud-wide skull across two jumpers. The cheeks stay
-- within the width of the neck. Each short bill uses a curved blade.
function smallHead(x,z,y,c,mask,bill,crest)
  panel(x-1,z,y,"J",c,0,function()
    plate(0,-1,0,1,3,mask)
    brick(0,-1,1,1,1,c)
    face(0,0,1,"R",0,"pupils",0,0,0)
    face(0,1,1,"F",c,"claw",bill,bill)
    plate(0,-1,4,1,3,c)
    piece("stem",0,0,5,crest,"L")
    piece("cheese",0,1,5,c,"F")
    piece("cheese",0,-1,5,c,"B")
  end)
end

-- A narrow ten-stud spine. The four-stud crossbar carries two legs.
-- Side, front and rear ports remain open for independently selected modules.
function birdFrame(x,z,y,c,edge)
  plate(x-2,z+2,y,4,2,edge)
  plate(x-1,z,y+1,2,10,c)
  plate(x-1,z+1,y+2,2,10,c)
  plate(x-1,z+1,y+3,2,10,c)
  for _,pos in ipairs({1,8}) do
    local n=pos==1 and 4 or 2
    brick(x-1,z+pos,y+4,2,n,c)
    plate(x-1,z+pos,y+7,2,n,edge)
    plate(x-1,z+pos,y+8,2,n,edge)
  end
  plate(x-1,z+1,y+9,2,10,c)
  plate(x-1,z+5,y+10,2,6,edge)
  return y+11
end

-- Joint-8 sockets carry the tilted vanes. The horizontal pair is fixed to
-- the spine via front studs. For this pair, rotate the local stud addresses
-- around the root to avoid a bearing that could slowly roll under load.
local function pinion(x,z,y,mount,angle,spot,blade,rim,accent,heart,leaf,root)
  local s=angle>0 and 1 or -1
  local lateral=mount=="F"
  local function map(a,b,w,d,dr)
    if not lateral then return a,b,w,d,dr end
    local pos={F=0,R=1,B=2,L=3}
    local facing=({"F","R","B","L"})[((pos[dr or "F"]-s)%4)+1]
    if s==1 then return 3-b-d,a,d,w,facing end
    return b-1,2-a-w,d,w,facing
  end
  local function detail(name,a,b,w,d,h,c,dr)
    local u,v,_,_,o=map(a,b,w,d,dr)
    piece(name,u,v,h,c,o)
  end
  local function back(t,d,c)
    local u,v,m,n=map(0,t,2,d)
    plate(u,v,0,m,n,c)
  end
  panel(x,z,y,mount,blade,lateral and 0 or angle,function()
    -- One long spar ties the tip to both wings.
    back(-14,10,rim)
    back(-1,lateral and 4 or 2,blade)
    detail("wingLeft",-2,-12,3,12,1,blade,"F")
    detail("wingRight",1,-12,3,12,1,blade,"F")
    detail("roundEnd",-2,-14,6,2,1,leaf,"B")
    local u,v=map(-1,-14,4,4)
    rosette(u,v,2,rim,accent,heart,297)
    for _,a in ipairs({-1,2}) do
      for _,b in ipairs({-9,-6}) do
        detail("trefoil",a,b,1,1,2,leaf,a==-1 and "B" or "L")
        detail("flower",a,b,1,1,3,spot,"B")
      end
    end
    if lateral then
      plate(s==1 and 1 or -1,0,1,2,2,blade)
    else
      local t=s==1 and 0 or 1
      piece("socket",t,0,1,71,"R")
      plate(1-t,0,1,1,1,blade)
    end
    detail("shield",0,-2,2,3,2,root or 2,"B")
    detail("trefoil",s==1 and 1 or 0,-4,1,1,2,leaf,s==1 and "R" or "F")
    detail("flower",s==1 and 1 or 0,-4,1,1,3,spot,"B")
  end)
end

-- Offset, seat height, inclination, and mounting plate for each pair.
-- Keep the shoulder mounts low so the neck appears against the open fan.
function plumes(x,z,y,spot,blade,rim,accent,heart,leaf,root)
  technique("display-plumes")
  for i,r in ipairs({{1,15,8,"S"},{1.5,11,38,"E"},{2,7,62,"S"},{2,0,90,"F"}}) do
    local offset,h,tilt,mount=table.unpack(r)
    for _,s in ipairs({-1,1}) do
      section("Feather "..i..(s==1 and "R" or "L"))
      local u=x+offset*s-(mount=="E" and .5 or 1)
      pinion(u,z+(mount=="F" and -1 or 1),y+h,mount,s*tilt,spot,blade,rim,accent,heart,leaf,root)
    end
  end
end

-- Convex shoulders meet a pair of receding curves on each folded wing.
function mantle(x,z,y,side,c,edge,shade)
  assert(side=="R" or side=="L","mantle needs a side")
  shade=shade or c
  local right=side=="R"
  local function col(u,n) return right and u or 2-u-n end
  panel(x,z,y,side,c,0,function()
    plate(col(-1,2),-2,0,2,6,c)
    plate(col(1,2),-1,0,2,4,c)
    local a=col(-3,3)
    piece("round3",a,-2,1,c,right and "F" or "L")
    piece("round3",a,1,1,c,right and "R" or "B")
    piece("shell",a,-2,2,c,right and "L" or "B")
    piece("shell",a,1,2,c,right and "F" or "R")
    plate(col(0,2),-1,1,2,4,edge)
    plate(col(2,1),-1,1,1,4,edge)
    plate(col(0,1),-1,2,1,4,c)
    piece("bow2",col(0,3),-1,2,shade,right and "R" or "L")
    piece("bow2",col(0,3),1,2,edge,right and "R" or "L")
    piece("tie2",col(0,2),-2,1,edge,"B")
    piece("curve",col(0,2),-2,2,edge,right and "R" or "L")
  end)
end

-- The middle two layers occupy the steps inside the curved shell.
function bib(x,z,y,c)
  panel(x-1,z,y,"F",c,0,function()
    plate(0,-3,0,2,8,c)
    plate(0,-1,1,2,4,c)
    plate(0,0,2,2,2,c)
    piece("bonnet",0,-3,1,c,"B")
    piece("bonnet",0,1,1,c,"F")
  end)
end

-- The hip, tail, and shoulder seats share the same two-wide keel.
function keelFrame(x,z,y,c,edge,shade,tail,flank)
  shade=shade or c
  tail=tail or c
  flank=flank or c
  -- Bottom two fan panels, then narrow keel.
  piece("inverse2",x-1,z+5,y-2,c,"B")
  brick(x-1,z+8,y-2,2,1,c)
  plate(x-1,z+7,y-3,2,2,edge)
  plate(x-3,z-1,y-1,6,1,tail)
  plate(x-2,z+1,y,4,2,c)
  plate(x-1,z-1,y,2,2,tail)
  plate(x-1,z-1,y+1,2,10,c)
  piece("tieBlock",x-1,z-1,y+2,tail,"B")
  brick(x-1,z+1,y+2,2,8,c)
  -- Keep the two outer studs clear of the lower socket approach.
  piece("tie4",x-2,z-1,y+5,tail,"B")
  plate(x-1,z-1,y+6,2,2,tail)
  -- Join the rear studs across the waist, leaving slots for the three ball pairs.
  plate(x-1,z+2,y+6,2,2,c)
  plate(x-1,z,y+5,2,4,c)
  plate(x-2,z+1,y+6,4,1,edge)
  for _,u in ipairs({x-3,x+2}) do piece("cheese",u,z+1,y+8,edge,u<x and "L" or "R") end
  plate(x-1,z+1,y+7,2,1,c)
  brick(x-2,z+1,y+8,4,1,c)
  brick(x-1,z+2,y+7,2,2,c)
  brick(x-1,z+6,y+5,2,2,c)
  brick(x-1,z+6,y+8,2,2,c)
  plate(x-2,z+2,y+10,4,1,c)
  plate(x-1,z+3,y+10,2,3,c)
  plate(x-1,z+8,y+10,2,1,c)
  plate(x-1,z+1,y+11,2,8,c)
  brick(x-1,z+1,y+12,2,2,c)
  for _,u in ipairs({x-2,x+1}) do piece("slope",u,z+1,y+12,edge,"B") end
  tile(x-2,z+1,y+16,4,1,shade)
  piece("cheese2",x-1,z+2,y+15,shade,"F")
  brick(x-1,z+3,y+12,2,6,c)
  piece("bonnet",x-1,z+3,y+15,shade,"B")
  plate(x-1,z+5,y+15,2,2,shade)
  plate(x-1,z+6,y+16,2,1,shade)
  plate(x-1,z+7,y+15,2,2,c)
  plate(x-1,z+7,y+16,2,2,c)
  for _,u in ipairs({x-2,x+1}) do
    brick(u,z+1,y+1,1,2,c)
    plate(u,z+1,y+4,1,2,edge)
    plate(u,z+1,y+5,1,2,c)
    piece("cheese",u,z+2,y+6,flank,"F")
  end
  return y+17
end

-- A half-stud offset puts the narrow throat on the centre seam.
function crestedHead(x,z,y,c,mask,bill,crest,throat,nape)
  technique("crested-head")
  panel(x-1,z,y,"J",c,0,function()
    face(0,1,0,"F",c,"throat",throat,0)
    face(0,0,0,"B",nape,"throat",nape,0)
    plate(0,-1,5,1,3,mask)
    brick(0,-1,6,1,1,nape)
    face(0,0,6,"R",0,"pupils",0,0,0)
    face(0,1,6,"F",c,"claw",bill,bill)
    plate(0,-1,9,1,3,c)
    piece("stem",0,0,10,crest,"L")
    piece("cheese",0,1,10,throat,"F")
    piece("cheese",0,-1,10,nape,"B")
  end)
end

-- A low spine between the shoulder studs, with a rear hinge ledge.
-- Index each seat from the same origin. Leave the wing ports and the
-- crossbar open so the outer assemblies can be attached independently.
function walkingKeel(x,z,y,breast,belly,back)
  plate(x-2,z+2,y,4,2,belly)
  plate(x-1,z+1,y+1,2,10,belly)
  piece("inverse2",x-1,z+4,y-2,belly,"B")
  piece("inverse2",x-1,z+7,y-2,belly,"F")
  brick(x-1,z+1,y+2,2,8,breast)
  brick(x-1,z+9,y+2,2,2,breast)
  brick(x-1,z+1,y+5,2,4,back)
  plate(x-1,z+2,y+8,2,3,back)
  plate(x-1,z+2,y+9,2,3,back)
  brick(x-1,z+7,y+5,2,3,breast)
  plate(x-1,z+7,y+8,2,3,breast)
  plate(x-1,z+7,y+9,2,3,breast)
  plate(x-2,z,y+8,4,2,back)
  plate(x-1,z+1,y+9,2,1,back)
  plate(x-2,z,y+10,4,1,back)
  plate(x-1,z+1,y+10,2,10,back)
  brick(x-1,z-1,y+11,2,8,back)
  brick(x-1,z+7,y+11,2,2,back)
  brick(x-1,z+9,y+11,2,2,breast)

  plate(x-1,z+5,y+14,2,2,back)
  plate(x-1,z+6,y+15,2,1,back)
  piece("sweep",x-1,z-1,y+14,back,"B")
  piece("curve2",x-1,z+7,y+14,breast,"F")
  plate(x-1,z+7,y+14,2,1,breast)
  plate(x-1,z+9,y+14,2,2,breast)
  return y+15
end

-- Two shins straddle the keel. Each foot has three molded toes, the
-- projecting end of the pad behind the ankle, and a short hind toe.
function walkingFeet(x,z,y,leg,tip,short)
  technique("walking-feet")
  tip=tip or leg
  -- Keep the narrow post, cone, ankle and heel in a common catalog color.
  if leg==28 then leg=19 elseif leg==484 or leg==308 then leg=70 end
  for _,s in ipairs({-1,1}) do
    local ankle=x+(s==1 and 1 or -2)
    local outside=ankle+s
    local edge=math.min(ankle,outside)
    piece("pad",ankle,z-1,y,leg,"R")
    piece("toes",edge,z+1,y+1,tip,"F")
    piece("tooth",ankle,z-2,y+1,tip,"B")
    piece("round",ankle,z,y+1,leg)
    piece("cheese",outside,z+1,y+2,leg,s==1 and "R" or "L")
    piece("bar",ankle,z,y+2,leg,"R")
    for r=0,1 do
      if not short then piece("post",ankle,z+r,y+3,leg) end
      piece("cone",ankle,z+r,y+(short and 3 or 6),leg)
    end
    piece("bar",ankle,z,y+(short and 6 or 9),leg,"R")
  end
  return y+(short and 7 or 10)
end

-- The headlight sill partially recesses the eye without leaving a hole.
-- Use the same color as the neck for any unwanted stripe or cheek.
function smoothHead(x,z,y,cap,mask,bill,ring,throat,compact)
  if bill==19 then bill=28 end
  if compact then
    piece("disk",x-1,z,y,throat)
    y=y-2
  else
    piece("drum",x-1,z,y,throat)
  end
  piece("disk",x-1,z,y+3,ring)
  piece("drum",x-1,z,y+4,cap)
  plate(x-1,z-1,y+7,2,4,cap)
  brick(x-1,z-1,y+8,2,1,cap)
  brick(x-1,z,y+8,2,1,mask)
  face(x-1,z+1,y+8,"L",mask,"recessedPupil",0)
  face(x,z+1,y+8,"R",mask,"recessedPupil",0)
  plate(x-1,z+2,y+8,2,1,bill)
  piece("point",x-1,z+2,y+8,bill,"F")
  plate(x-1,z,y+11,2,2,cap)
  piece("curve2",x-1,z-1,y+11,cap,"B")
  piece("curve2",x-1,z+1,y+11,cap,"F")
end

-- Two convex quarters at the shoulder, tapering to two staggered
-- primaries. The backing has only a four-stud contact with the body.
function foldedCoverts(x,z,y,side,shoulder,cover,tip)
  local r=side=="R"
  assert(r or side=="L","Use L or R")
  local function u(d,n) return r and d or 2-d-n end
  local aft=r and "R" or "L"
  panel(x,z,y,side,cover,0,function()
    plate(0,0,0,2,2,tip)
    plate(u(-1,2),-2,1,2,6,shoulder)
    plate(u(1,2),-1,1,2,4,cover)
    local a=u(-3,3)
    piece("round3",a,-2,2,shoulder,r and "F" or "L")
    piece("round3",a,1,2,shoulder,r and "R" or "B")
    piece("shell",a,-2,3,shoulder,r and "L" or "B")
    piece("shell",a,1,3,shoulder,r and "F" or "R")
    plate(u(0,2),-1,2,2,4,cover)
    plate(u(2,2),-1,2,2,4,cover)
    plate(u(0,1),-1,3,1,4,shoulder)
    piece("bow2",u(0,3),-1,3,shoulder,aft)
    piece("bow2",u(0,3),1,3,cover,aft)
    plate(u(3,4),-1,3,4,2,cover)
    plate(u(3,3),1,3,3,2,cover)
    piece("point",u(6,2),-1,4,tip,aft)
    piece("point",u(5,2),1,4,tip,aft)
    plate(u(6,1),-1,4,1,2,tip)
    plate(u(5,1),1,4,1,2,tip)
    piece("bow2",u(3,3),-1,4,cover,aft)
    piece("curve2",u(3,2),1,4,shoulder,aft)
    plate(u(3,1),-1,4,1,4,cover)
    plate(u(0,2),-2,2,2,1,shoulder)
    piece("curve",u(0,2),-2,3,shoulder,aft)
  end)
end

-- The lower half of the chest rounds into a narrower curved throat.
function curvedBib(x,z,y,c,throat)
  throat=throat or c
  panel(x-1,z,y,"F",c,0,function()
    plate(-1,-1,0,4,4,c)
    plate(0,-2,0,2,1,c)
    for _,a in ipairs({-2,1}) do
      piece("round3",a,1,1,c,a==1 and "B" or "R")
      piece("shell",a,1,2,c,a==1 and "R" or "F")
    end
    plate(0,-2,1,2,3,throat)
    plate(0,0,2,2,1,throat)
    piece("bow2",0,-2,2,throat,"B")
    for _,a in ipairs({-1,2}) do
      plate(a,0,1,1,1,c)
      piece("curve",a,-1,1,c,"B")
    end
  end)
end

-- A common hinge axis takes the load. Two overlapping spars carry
-- the feather pattern, so the bands add no steps to the shaft.
function trailingTail(x,z,y,root,blade,stripe,length)
  technique("trailing-tail")
  length=length or 18
  assert(length==10 or length==14 or length==18,"tail length must be 10, 14 or 18")
  stripe=stripe or blade
  local span=length-6
  local beam=math.max(6,span)
  panel(x-2,z,y,"D",0,22.5,function()
    plate(0,-1,0,4,2,root)
    plate(1,-beam-1,0,2,beam,blade)
    piece("keel",0,-5,1,root,"B")
    tile(1,-1,4,2,2,root)
    plate(1,-length+1,1,2,span,blade)
    for k=6,length-6,4 do
      if stripe==blade then
        tile(1,-k-3,2,2,4,blade)
      else
        tile(1,-k,2,2,1,stripe)
        tile(1,-k-3,2,2,3,blade)
      end
    end
    tile(1,4-length,2,2,1,stripe)
    tile(1,2-length,2,2,2,blade)
    plate(1,1-length,2,2,1,stripe)
    piece("point",1,-length,2,stripe,"B")
  end)
end

-- Lower, continuous torso for walking birds. Keep the wing roots
-- ahead of the legs. The two inverted curves hang from the spinal
-- plate, with the middle bridge one plate lower than its ends.
function archedKeel(x,z,y,breast,belly,back)
  technique("arched-keel")
  plate(x-2,z+2,y,4,2,belly)
  plate(x-1,z+1,y+1,2,10,belly)
  piece("undercurve",x-1,z+4,y-1,belly,"B")
  piece("undercurve",x-1,z+8,y-1,belly,"F")
  plate(x-1,z+6,y-1,2,2,belly)
  plate(x-1,z+5,y,2,4,belly)
  brick(x-1,z+1,y+2,2,8,breast)
  brick(x-1,z+9,y+2,2,2,breast)
  brick(x-1,z+1,y+5,2,6,back)
  brick(x-1,z+1,y+8,2,6,back)
  plate(x-1,z+7,y+5,2,4,breast)
  plate(x-1,z+7,y+6,2,4,breast)
  brick(x-1,z+9,y+7,2,1,breast)
  plate(x-1,z+9,y+10,2,1,breast)
  plate(x-1,z+9,y+11,2,1,breast)
  plate(x-2,z,y+8,4,1,back)
  plate(x-2,z,y+10,4,1,back)
  brick(x-1,z-1,y+11,2,8,back)
  brick(x-1,z+7,y+12,2,4,breast)
  plate(x-1,z+5,y+14,2,2,back)
  plate(x-1,z+6,y+15,2,1,back)
  piece("sweep",x-1,z-1,y+14,back,"B")
  piece("curve2",x-1,z+7,y+15,breast,"F")
  plate(x-1,z+7,y+15,2,1,breast)
  return y+15
end

-- The short bill projects beyond the throat. The inverted slope
-- fills the step below it. The crown curves across both axes.
function roundedHead(x,z,y,cap,mask,bill,ring,throat,compact)
  technique("rounded-head")
  if bill==19 then bill=28 end
  if compact then
    piece("disk",x-1,z,y,throat)
    y=y-2
  else
    piece("drum",x-1,z,y,throat==484 and 70 or throat)
  end
  piece("disk",x-1,z,y+3,ring)
  piece("drum",x-1,z,y+4,cap)
  piece("undercurve",x-1,z+2,y+5,cap,"F")
  plate(x-1,z+2,y+6,2,1,cap)
  plate(x-1,z,y+7,2,4,cap)
  brick(x-1,z+1,y+8,2,1,mask)
  face(x-1,z+2,y+8,"L",mask,"recessedPupil",0)
  face(x,z+2,y+8,"R",mask,"recessedPupil",0)
  plate(x-1,z+3,y+8,2,1,bill)
  piece("point",x-1,z+3,y+8,bill,"F")
  brick(x-1,z,y+8,2,1,cap)
  piece("cornerCap",x-1,z,y+11,cap,"B")
  piece("cornerCap",x,z,y+11,cap,"B")
  piece("archCap",x-1,z+1,y+11,cap,"L")
  piece("archCap",x,z+1,y+11,cap,"R")
  piece("cornerCap",x-1,z+2,y+11,cap,"F")
  piece("cornerCap",x,z+2,y+11,cap,"F")
end

-- The lateral 3x2 bricks bridge the rounded leading edge and the
-- mirrored eight-stud curves. The lowest row clears the hips.
function sweptWing(x,z,y,side,shoulder,cover,tip,bars)
  technique("swept-wing")
  local r=side=="R"
  assert(r or side=="L","Use L or R")
  local function u(d,n) return r and d or 2-d-n end
  local aft=r and "R" or "L"
  panel(x,z,y,side,cover,0,function()
    for _,v in ipairs({-2,0,2}) do
      brick(u(-1,3),v,0,3,2,cover)
    end
    local a=u(-3,3)
    piece("shell",a,-2,3,cover,r and "L" or "B")
    piece("shell",a,1,3,cover,r and "F" or "R")
    piece("fairingRight",u(0,8),r and -2 or 1,0,shoulder,aft)
    piece("fairingLeft",u(0,8),r and 1 or -2,0,shoulder,aft)
    if bars then
      -- Alternate three narrow pinions on the outer seat of each folded wing.
      for v=-1,1,2 do plate(u(0,3),v,6,3,2,cover) end
      for i=0,2 do
        tile(u(i,1),-1,7,1,4,i==1 and cover or tip)
      end
    else
      piece("shield",u(0,3),0,6,tip,aft)
    end
  end)
end

-- The corner elements wrap a four-wide frame. Keep the two outer
-- rows narrow so no stud sticks out past the arc.
function ovalBreast(x,z,y,c,throat)
  technique("oval-breast")
  throat=throat or c
  panel(x-1,z,y,"F",c,0,function()
    plate(-1,-1,0,4,4,c)
    plate(0,-2,0,2,1,throat)
    plate(0,3,0,2,1,c)
    piece("quadrant",-1,-2,1,throat,"L")
    piece("quadrant",1,-2,1,throat,"B")
    piece("quadrant",-1,2,1,c,"F")
    piece("quadrant",1,2,1,c,"R")
    piece("ridge",-1,0,1,c,"R")
    piece("ridge",-1,1,1,c,"R")
  end)
end
