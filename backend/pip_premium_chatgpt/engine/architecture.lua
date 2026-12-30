-- Dimensional tools for roofs and their end walls. x,z is the minimum wall corner,
-- y the top stud plane of the two rails. Plate heights use the real 8:20 ratio.
function gable(x,z,y,w,d,pitch,roof,trim,wall,options)
  technique("hinged-gable")
  local o=options or {}
  if o.glass then technique("glazed-gable") end
  assert(w%2==0 and w>=12 and w<=52 and d>=6 and d<=48,"gable needs even width 12..52 and depth 6..48")
  local a=29
  for _,q in ipairs({18,22,25,27,29,30,32,35,38,40,42,45,48,50,52,55,58,60,62,65,68,70}) do
    if math.abs(q-pitch)<math.abs(a-pitch) then a=q end
  end
  local c,s=math.cos(math.rad(a)),math.sin(math.rad(a))
  local cx=x+w//2
  local run=math.floor(((w-3)*10+10*s-0.5)/(20*c)+0.5)
  local extra=(a<=38 and o.overhang~=false) and 1 or 0
  local peak=y+math.ceil((14+34*c+(20*run-10)*s+9)/8)
  local function height(k)
    k=math.min(w-1-k,k)
    if k<1 then return 0 end
    if k>=w//2-1 then return peak-y-2 end
    return math.floor((14+10/c+(20*k-10)*s/c-5)/8)
  end
  for _,endZ in ipairs({z,z+d-1}) do
    local front=endZ==z+d-1
    local color=front and o.glass and 40 or wall
    section(front and "front gable" or "rear gable")
    for i=1,w-2 do
      box(x+i,endZ,y,1,1,height(i),color)
    end
    if front and (o.window or o.glass) then
      local n=o.glass and w-4 or math.min(8,2*math.max(1,math.floor(w/10)))
      local b=cx-n//2
      for k=b,b+n-2,2 do
        local h=math.min(height(k-x),height(k+1-x))
        local count=math.min((h-2)//6, o.glass and 32 or 2)
        if count>0 then
          local p=y+(o.glass and 1 or math.max(1,(h-6*count)//2))
          plate(k,endZ,p-1,2,1,trim)
          for j=0,count-1 do piece("sideGlass",k,endZ,p+6*j,40,"F") end
          plate(k,endZ,p+6*count,2,1,trim)
        end
      end
    end
    if o.detail then o.detail(x,endZ,y,w,front,height) end
  end
  section("ridge and flashing")
  -- Deep roofs need intermediate joists or a different roof design.
  for j=0,1 do
    local start=z-1
    local n=d+2
    while n>0 do
      local len=math.min(j==1 and start==z-1 and 6 or 12,n)
      if n-len==1 then len=len-1 end
      if len==11 or len==9 or len==7 then len=len-2 end
      plate(cx-1,start,peak-2+j,2,len,trim)
      start,n=start+len,n-len
    end
  end
  local flue=o.flue and math.min(z+d-2,math.max(z,z+math.floor(d*0.37)))
  for k=z-1,z+d do
    if not flue or (k~=flue and k~=flue+1) then piece("ridge",cx-2,k,peak-1,trim,"R") end
  end
  if flue then
    section("stovepipe")
    if o.brickStack then
      for k=0,2 do brick(cx-1,flue,peak+3*k,2,2,o.brickStack) end
      tile(cx-1,flue,peak+9,2,2,0)
    else
      piece("disk",cx-1,flue,peak,71)
      for k=0,2 do piece("drum",cx-1,flue,peak+1+3*k,72) end
      piece("coin",cx-1,flue,peak+10,0)
    end
  end
  section("left roof plane")
  roofplane(x,z,y,"L",d,run+extra,extra,a,trim,roof,o.rib or 0)
  section("right roof plane")
  roofplane(x+w-1,z,y,"R",d,run+extra,extra,a,trim,roof,o.rib or 0)
  return peak+1
end

-- Make one cluster on the end of a branch. Face away from the trunk, with
-- a single root socket, one larger spray and small overlapping tips.
local function crown(x,z,y,dx,dz,big,palette,k,full,short)
  local function pt(u,v) return x+dz*u+dx*v,z-dx*u+dz*v end
  local function shade(n) return palette[1+(k+n)%#palette] end
  local function spread(name,u,v,h,half,len,col)
    local x1,z1=pt(u-half,v)
    local x2,z2=pt(u+half,v+len)
    local face=dx==1 and "L" or dx==-1 and "R" or dz==1 and "B" or "F"
    piece(name,math.min(x1,x2),math.min(z1,z2),y+h,col,face)
  end
  local function tip(u,v,h,t)
    local a,b=pt(u,v)
    piece("trefoil",a,b,y+h,shade(t),dx==1 and "B" or dx==-1 and "F" or dz==1 and "L" or "R")
  end
  if big then
    spread("frond",0,0,0,2,5,shade(0))
    local side=k%2==0 and 1 or -1
    if short then
      tip(-2*side,3,1,2)
      tip(side,2,1,1)
      return
    end
    spread("leaf",2*side,3,1,1,3,shade(1))
    if full then
      spread("leaf",-2*side,3,1,1,3,shade(2))
      tip(-2*side,6,2,4)
    else
      tip(-2*side,5,1,2)
      tip(-side,2,1,4)
    end
    tip(2*side,6,2,3)
  else
    spread("leaf",0,0,0,1,3,shade(0))
    tip(0,3,1,1)
    tip(1,1,1,2)
  end
end

-- Split a deciduous tree into two independent leaders. Alternate their
-- inward-facing sprays at different heights until the shorter top is clear.
-- Each load-bearing joint spans two or more studs. Only the tips are cantilevered.
local function layered(x,z,y,h,pine,palette,seed,wood,slender)
  local function stem(a,b,t,n,color)
    while n>=3 do
      piece("drum",a,b,t,color or wood)
      t,n=t+3,n-3
    end
    for i=1,n do piece("disk",a,b,t+i-1,color or wood) end
  end
  local split=y+math.floor(h*(pine and 0.15 or 0.28))
  if slender and not pine then split=math.min(y+h-20,y+math.floor(h*0.44)) end
  local function leader(a,b,start,top,s,k,join)
    -- Offset the primary leader back towards the light above the lower crown.
    local t=start
    local last=top-(pine and 7 or 8)
    while t<=last do
      local f=(t-start)/(top-start)
      local across=k%2==0
      local dx=across and 1 or 0
      local dz=1-dx
      local reach=pine and not slender and f<0.24 and 3 or 2
      local l=(across and s==1) and 0 or reach
      local r=(across and s==-1) and 0 or reach
      local shade=pine and palette[1] or wood
      -- A one-stud-wide bough leaves the socket free to turn. The next
      -- round trunk section catches both central studs across the bough.
      local off=(pine or s==0 or across) and (k//2)%2 or (s+1)//2
      plate(a-dx*l+dz*off,b-dz*l+dx*off,t,1+dx*(l+r+1),1+dz*(l+r+1),shade)
      for _,side in ipairs({-1,1}) do
        local gap=side==1 and r or l
        if gap>0 then
          local endPos=side==1 and gap+1 or -gap
          local big=f<(pine and (0.55+0.08*side) or 0.9) and (pine or k%5~=0 or side==s)
          if slender and not pine then big=not across and (k+side)%3==0 end
          local angle=8+(k*17+side*7+seed)%15
          if not pine and not across and s~=0 then
            angle=-side*s*((k//2+seed)%3==0 and 16 or -19)
            if join and t>=join-8 then angle=-18*s*side end
          elseif (k//2+side+seed)%2==0 then angle=-angle end
          panel(a+dx*endPos+dz*off,b+dz*endPos+dx*off,t+1,"T",shade,angle,function()
            crown(0,0,0,dx*side,dz*side,big,palette,k+side+seed,k%3~=0,slender)
          end)
        end
      end
      local step=pine and (slender and 4 or 3+k%2) or 4
      if not pine and slender then step=(t-start)%14==0 and 6 or 8 end
      if t+step>last then break end
      if join and t>=join and s~=0 then
        for i=1,3 do
          plate(a-math.max(0,s),b,t+i,3,2,wood)
          a=a-s
        end
        stem(a,b,t+4,step-4,wood)
        s=0
      elseif step>=6 and (k+seed)%3==1 then
        -- Bend the limb in depth above this spray and continue on two studs.
        local bend=(k//3+seed)%2==0 and 1 or -1
        stem(a,b,t+1,3,shade)
        plate(a,b+math.min(0,bend),t+4,2,3,shade)
        b=b+bend
        stem(a,b,t+5,step-5,shade)
      else
        stem(a,b,t+1,step-1,shade)
      end
      t,k=t+step,k+1
    end
    if pine then
      stem(a,b,t+1,top-t-4,palette[1])
      piece("taper",a,b,top-3,palette[1])
    else
      stem(a,b,t+1,top-t-5,wood)
      if top==y+h then
        -- Short trees may reach their cap before there is room to lean.
        -- Span back toward the trunk to balance the taller half.
        local center=a-2*s
        plate(center-1+math.min(0,s),b,top-4,4+2*math.abs(s),2,palette[1])
        for _,side in ipairs({-1,1}) do
          crown(center+(side==1 and 2 or -1),b+(side+1)//2,top-3,side,0,true,palette,k+side,true,slender)
        end
        piece("disk",center,b,top-3,palette[2] or palette[1])
        crown(center,b+1,top-2,0,1,false,palette,k,true)
      else
        plate(a,b-1,top-4,2,4,palette[1])
        for _,side in ipairs({-1,1}) do
          crown(a+(1+s)//2,b+(side==1 and 2 or -1),top-3,0,side,true,palette,k+side,true,slender)
        end
      end
    end
  end
  if pine then
    stem(x,z,y,split-y)
    leader(x,z,split,y+h,0,seed)
  else
    local shift=seed%2==0 and 1 or -1
    stem(x,z,y,split-y-4)
    plate(x,z+math.min(0,shift),split-4,2,3,wood)
    z=z+shift
    stem(x,z,split-3,3)
    plate(x-1,z,split,4,2,wood)
    for i=1,2 do
      plate(x-i-1,z,split+i,3,2,wood)
      plate(x+i,z,split+i,3,2,wood)
    end
    local fork=y+h-math.max(7,math.floor(h*0.26))
    for _,s in ipairs({-1,1}) do
      local a=x+3*s
      stem(a,z,split+3,1)
      leader(a,z,split+4,s==shift and fork or y+h,s,seed+(s+1)//2,s~=shift and fork)
    end
  end
end

-- Ground cover. A sloping three-leaf plant and a small flowering sprig
-- share the two molded sockets of a leaf anchored at both ends.
function understory(x,z,y,green,bloom)
  technique("understory")
  green=green or 288
  piece("leaf",x+1,z+2,y,green,"B")
  piece("canopy",x+2,z+2,y+1,2,"F")
  piece("trefoil",x+2,z+5,y+1,green,"F")
  if bloom then piece("flower",x+2,z+5,y+2,bloom) end
end

-- Trunk is on the 2x2 patch x..x+1,z..z+1. Grow a staggered crown from
-- alternating cross-ties. Small upper forks keep the center of gravity low.
function woodland(x,z,y,height,kind,palette,seed,wood,style)
  technique("branch-canopy")
  local pine=kind=="fir"
  assert(pine or kind=="maple","woodland kind fir or maple")
  assert(height>=28 and height<=125,"tree height 28..125")
  wood=wood or 70
  seed=seed or 0
  palette=palette or (pine and {288,288,2,288} or {484,25,191,320,25})
  if style=="layered" or style=="slender" then
    technique(style=="slender" and "slender-canopy" or "layered-canopy")
    return layered(x,z,y,height,pine,palette,seed,wood,style=="slender")
  end
  local top=y+height
  local first=y+math.floor(height*(pine and 0.22 or 0.39))
  local function trunk(bot,h)
    while h>=3 do
      piece("drum",x,z,bot,wood)
      bot,h=bot+3,h-3
    end
    if h>0 then box(x,z,bot,2,2,h,wood) end
  end
  trunk(y,first-y)
  local t,k=first,seed
  while t<=top-6 do
    local f=(t-first)/(top-first)
    local wide=f<(pine and 0.55 or 0.9)
    local a=pine and 1 or (1+(k*3+seed)%4)
    local b=pine and 1 or (1+(k+2)%4)
    if f>0.7 then a,b=1,1 end
    local dx=k%2==0 and 1 or 0
    local dz=1-dx
    if (a+b)%2==1 then b=math.max(1,b-1) end
    if (a+b)%2==1 then a=a-1 end
    local len=a+b+2
    -- Two overlaid continuous plates if individual long stock is scarce.
    local tint=pine and 288 or wood
    plate(x-dx*a,z-dz*a,t,2+(len-2)*dx,2+(len-2)*dz,tint)
    plate(x-dx*a,z-dz*a,t+1,2+(len-2)*dx,2+(len-2)*dz,tint)
    for _,s in ipairs({-1,1}) do
      local off=s==1 and b+1 or -a
      local offset=(k//2+seed+(s==1 and 1 or 0))%2
      local u,v=x+dx*off+dz*offset,z+dz*off+dx*offset
      crown(u,v,t+2,dx*s,dz*s,wide and (pine or (k+s)%3~=0),palette,k+s+seed)
    end
    local step=5+(k+seed)%2
    if t+step>top-6 then break end
    trunk(t+2,step-2)
    if not pine and (k-seed==1 or k-seed==4) then
      local off=(seed+k//2)%2==0 and -1 or 1
      x,z=x+dz*off,z+dx*off
    end
    t,k=t+step,k+1
  end
  trunk(t+2,top-t-5)
  if pine then
    piece("disk",x,z,top-3,palette[1])
    piece("trefoil",x,z,top-2,palette[1],"F")
    piece("trefoil",x+1,z+1,top-2,palette[1],"B")
  else
    crown(x+1,z+1,top-3,0,1,true,palette,seed+1)
  end
end

function timberStoreys(w,d,levels,wall,door)
  technique("timber-casement")
  assert(w>=20 and w<=36 and w%2==0 and d>=8 and d<=30 and levels>=1 and levels<=3,"storey dimensions")
  section("foundation")
  box(0,0,0,w,d,3,71)
  for level=0,levels-1 do
   local y=3+level*18
   section("siding")
   box(0,0,y,w,d,18,wall)
   erase(1,1,y,w-2,d-2,18)
   for _,x in ipairs({0,w-1}) do paint(x,0,y,1,d,18,15);paint(x,1,y,1,d-2,18,wall) end
   for _,x in ipairs({2,w-7}) do
    section("framed windows")
    paint(x,d-1,y+3,5,1,12,15)
    for _,off in ipairs({0,3}) do
     erase(x+off,d-1,y+4,2,1,9)
     piece("sideGlass",x+off,d-1,y+4,40,"F")
     brick(x+off,d-1,y+10,2,1,40)
    end
    box(x,d-1,y+2,5,2,1,15)
   end
  end
  section("Entrance")
  paint(w//2-2,d-1,3,4,1,14,15)
  paint(w//2-1,d-1,3,2,1,12,door)
  face(w//2,d-1,8,"F",door,"dot",297)
  box(w//2-3,d,0,6,3,1,71)
  box(w//2-3,d,1,6,2,1,71)
  box(w//2-3,d,2,6,1,1,71)
  return 3+18*levels
end

function glassPavilion(d,span,wall,door,roof)
  technique("facade-bays")
  assert(d>=12 and d<=28 and span>=8 and span<=20,"pavilion dimensions")
  local w=30
  section("Foundation and porch")
  box(-span,0,0,w+span,d+1,2,71)
  section("Side walls")
  box(-span,0,2,w+span,1,16,wall)
  box(0,1,2,2,d-1,16,wall)
  box(w-2,1,2,2,d-1,16,wall)
  erase(0,6,8,2,4,6)
  for _,z in ipairs({6,8}) do
   piece("sideGlass",0,z,8,40,"L")
   piece("sideGlass",1,z,8,40,"L")
  end
  section("Glass facade")
  box(2,d-1,2,w-4,1,1,0)
  for _,x in ipairs({2,5,8,17,20,23}) do
   for j=0,1 do piece("sideGlass",x+1,d-1,3+6*j,40,"F") end
   box(x,d-1,3,1,1,12,0)
  end
  box(26,d-1,3,1,1,12,0)
  box(27,d-1,3,1,1,12,15)
  box(2,d-1,15,w-4,1,1,0)
  box(2,d-1,16,w-4,1,2,15)
  section("Door")
  box(11,d-1,3,1,1,12,0)
  box(12,d-1,3,4,1,12,door)
  box(16,d-1,3,1,1,12,0)
  face(12,d-1,8,"F",door,"dot",0)
  tile(12,d,2,4,1,71)
  section("Carport")
  for _,z in ipairs({3,d-1}) do box(1-span,z,2,1,1,13,15) end
  erase(-span,0,15,span,1,3)
  box(-span,0,15,span,d+1,2,15)
  box(-span,0,17,span,d+1,1,roof)
  section("Roof")
  box(-1,-1,18,w+2,d+3,2,15)
  box(-1,-1,20,w+2,d+3,1,roof)
  box(8,4,21,2,2,3,72)
  tile(8,4,24,2,2,0)
end

function palmTree(base,segments,angle)
  technique("palm-crown")
  assert(segments>=3 and segments<=10 and segments%1==0 and angle>=8 and angle<=20,"palm dimensions")
  section("Curved trunk")
  local y,x=base,0
  for i=1,segments do
   for j=0,2 do piece("drum",x,0,y+j*3,70) end
   y=y+9
   if i==segments//3 or i==2*segments//3 then
    plate(x,0,y,3,2,70)
    plate(x,0,y+1,3,2,70)
    x=x+1
    y=y+2
   end
  end
  section("Crown")
  for k=0,3 do
   local a=k%2==0 and 1 or 0
   local b=1-a
   plate(x-2*a+b,a-b*2,y,1+5*a,1+5*b,288)
   for _,s in ipairs({1,-1}) do
    local endpos=s==1 and 3 or -2
    local theta=k<2 and angle or -angle
    panel(x+a*endpos+b,b*endpos+a,y+1,"T",288,theta,function()
      local dir=a==1 and (s>0 and "L" or "R") or (s>0 and "B" or "F")
      local dx,dz=a*s,b*s
      local function point(u,v) return dz*u+dx*v,dx*u+dz*v end
      local function spray(kind,u,v,h,r,l,c)
        local p,q=point(u-r,v)
        local t,w=point(u+r,v+l)
        piece(kind,math.min(p,t),math.min(q,w),h,c,dir)
      end
      spray("frond",0,0,0,2,5,k<2 and 288 or 2)
      for _,side in ipairs({-1,1}) do spray("leaf",2*side,3,1,1,3,2) end
    end)
   end
   y=y+3
   if k<3 then piece("disk",x,0,y-2,288);piece("disk",x,0,y-1,288) end
  end
  piece("dome",x,0,y-2,2)
end
