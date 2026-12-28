-- Reusable small assemblies for the design sandbox. All coordinates x, z, y.
-- An opposed pair of toes on each side of a two-stud-wide horizontal bough.
function grip(x,z,y,blue,claw)
  technique("opposed-perch")
  blue=blue or 321
  claw=claw or 0
  -- A bare tooth tip cannot accept a stud rising through it.
  if y>=5 then erase(x,z-1,y-5,2,4,1) end
  plate(x,z-1,y,2,4,blue)
  for u=x,x+1 do
    piece("tooth",u,z-1,y-4,claw,"F")
    piece("tooth",u,z+1,y-4,claw,"B")
    piece("post",u,z-1,y-3,blue)
    piece("post",u,z+2,y-3,blue)
    piece("curve",u,z+1,y+1,blue,"F")
    piece("cheese",u,z-1,y+1,blue,"B")
  end
  brick(x,z,y+1,2,1,blue)
  plate(x,z,y+4,2,2,blue)
end

-- The two 2x2 offset plates leave daylight behind this fixed fan of feathers.
-- u runs aft, t runs down. Primary feathers get longer towards the tail.
function plume(x,z,y,side,cover,accent)
  assert(side=="R" or side=="L","plume requires R or L")
  cover=cover or 0
  accent=accent or cover
  panel(x,z,y,side,cover,0,function()
    local function left(u,width)
      if side=="R" then return u end
      return 2-u-width
    end
    plate(0,0,0,2,2,cover)
    plate(0,0,1,2,2,cover)
    plate(0,-1,2,2,6,cover)
    plate(left(2,2),1,2,2,4,cover)
    local rows={{-2,4},{-2,6},{-1,8},{0,8},{1,8},{2,6}}
    for i,row in ipairs(rows) do
      local t,u,n=i-2,row[1],row[2]
      local a=left(u,n)
      local c=i==5 and accent or cover
      plate(a,t,3,n,1,cover)
      if n==4 then
        piece("ridge",a,t,4,c,"R")
      else
        local kind=n==6 and "bow" or "arc4"
        piece(kind,a,t,4,c,"L")
        piece(kind,a+n//2,t,4,c,"R")
      end
    end
  end)
end

-- The stem stud is the exact starting coordinate for the leaf. A flower or
-- berry sits on its tip, which is three studs farther along the given axis.
function sprig(x,z,y,dir,green,petal,heart)
  local d=({F={0,1},B={0,-1},L={-1,0},R={1,0}})[dir]
  assert(d,"bad sprig direction")
  local dx,dz=d[1],d[2]
  local farx,farz=x+dx*3,z+dz*3
  piece("leaf",math.min(x,farx)-math.abs(dz),math.min(z,farz)-math.abs(dx),y,green or 2,dir)
  if petal then
    piece("flower",farx,farz,y+1,petal)
    piece("dot",farx,farz,y+2,heart or 14)
  end
end

-- A shaped flower with a center, raised a plate to clear neighboring studs.
function blossom(x,z,y,petal,heart)
  piece("round",x,z,y,2)
  piece("lily",x,z,y+1,petal or 4)
  piece("dot",x,z,y+4,heart or 14)
end

-- Rounded cap over an octagon. Omit the corner studs from the supporting plate.
-- Six to ten studs wide and deep, rises five plates. The center is tiled.
function crown(x,z,y,w,d,c,...)
  -- The nine-argument variant is used by earlier crested display birds.
  -- Keep the six-argument round cap intact when replaying perched builds.
  if select("#",...)==3 then return crestedHead(x,z,y,w,d,c,...) end
  assert(w>=6 and d>=6,"crown needs room for all four corner bricks")
  piece("domeCorner",x,z,y,c,"B")
  piece("domeCorner",x+w-2,z,y,c,"R")
  piece("domeCorner",x+w-2,z+d-2,y,c,"F")
  piece("domeCorner",x,z+d-2,y,c,"L")
  for i=x+2,x+w-3 do
    piece("domeEdge",i,z,y,c,"B")
    piece("domeEdge",i,z+d-2,y,c,"F")
  end
  for j=z+2,z+d-3 do
    piece("domeEdge",x,j,y,c,"L")
    piece("domeEdge",x+w-2,j,y,c,"R")
  end
  box(x+2,z+2,y,w-4,d-4,4,c)
  for i=x+2,x+w-3,2 do
    tile(i,z+2,y+4,math.min(2,x+w-2-i),d-4,c)
  end
end

-- Folded, overlapping flight feathers. Balance the panel close to its mount.
function flight(x,z,y,side,c,accent,angle)
  technique("layered-flight")
  assert(side=="L" or side=="R","flight needs a side wall")
  local sign=side=="R" and 1 or -1
  panel(x,z,y,side,c,sign*(angle or 0),function()
    local function left(a,n) return sign==1 and a or 2-a-n end
    plate(0,0,0,2,2,c)
    if not angle or angle==0 then plate(0,0,1,2,2,c) end
    local base=(not angle or angle==0) and 2 or 1
    plate(-1,-2,base,4,6,c)
    plate(left(3,2),-1,base,2,6,c)
    local rows={{-2,6},{-3,8},{-3,10},{-3,10},{-2,10},{0,8},{2,6}}
    for i,row in ipairs(rows) do
      local t,n=i-3,row[2]
      local a=left(row[1],n)
      plate(a,t,base+1,n,1,c)
      local edge= i==6 and accent or c
      if n==10 then
        piece("arc4",a,t,base+2,c,"L")
        plate(a+4,t,base+2,2,1,c)
        plate(a+4,t,base+3,2,1,c)
        tile(a+4,t,base+4,2,1,c)
        piece("arc4",a+6,t,base+2,c,"R")
      else
        local kind=n==8 and "arc4" or "bow"
        piece(kind,a,t,base+2,edge,"L")
        piece(kind,a+n//2,t,base+2,edge,"R")
      end
    end
  end)
end

-- Crosswise bows form a slim, convex folded wing on a single turntable.
function folded(x,z,y,side,c,accent,angle)
  technique("folded-wing")
  assert(side=="L" or side=="R","folded needs a side wall")
  local sign=side=="R" and 1 or -1
  panel(x,z,y,side,c,sign*(angle or 19),function()
    local function left(a,n) return sign==1 and a or 2-a-n end
    plate(left(-3,2),0,0,2,2,c)
    plate(left(-1,6),0,0,6,2,c)
    plate(left(-2,6),-2,0,6,2,c)
    plate(left(0,8),2,0,8,2,c)
    local rows={{-1,4},{-2,6},{-2,6},{-2,6},{-3,8},{-3,8},{-3,8},{-3,8},{-2,6},{-1,6},{0,4}}
    for i,row in ipairs(rows) do
      local t,n=row[1],row[2]
      local a=left(i-4,1)
      local edge= i==9 and accent or c
      plate(a,t,1,1,n,c)
      if n==4 then
        piece("ridge",a,t,2,c,"B")
        plate(a,t+1,2,1,2,c)
      else
        local kind=n==8 and "arc4" or "bow"
        piece(kind,a,t,2,c,"B")
        piece(kind,a,t+n//2,2,edge,"F")
      end
    end
  end)
end

-- A curved, six-stud-tall vertical panel. The variable width and strip
-- lengths round off the four corners. Mount the middle row at height y.
function breast(x,z,y,color,width)
  technique("faired-breast")
  width=width or 6
  assert(width==4 or width==6,"breast width must be 4 or 6")
  local first=1-width//2
  panel(x-1,z,y,"F",color,0,function()
    plate(first,-1,0,width,4,color)
    for _,row in ipairs({-2,3}) do plate(first+1,row,0,width-2,1,color) end
    for u=first+1,first+width-2,2 do
      plate(u,-2,1,2,6,color)
      plate(u,0,2,2,2,color)
      piece("bow2",u,-2,2,color,"B")
      piece("bow2",u,1,2,color,"F")
    end
    for _,u in ipairs({first,first+width-1}) do
      plate(u,0,1,1,2,color)
      piece("ridge",u,-1,1,color,"F")
    end
  end)
end

-- Long tapered upper mandible. Two parallel plates lap the lower jaw and
-- a central tongue enters the skull. The black tip is centered by offset studs.
function bill(x,z,y,reach,shell,tip,lower)
  technique("curved-bill")
  reach=reach or 12
  assert(reach==10 or reach==12 or reach==14,"bill reach 10, 12 or 14")
  lower=lower or shell
  local k=reach-10
  -- Anchorage extends two studs into the head.
  plate(x-1,z-2,y,2,k+4,lower)
  plate(x-1,z-2,y+1,2,k+8,shell)
  plate(x-1,z+k+2,y,2,4,lower)
  brick(x-1,z,y-3,2,k+1,lower)
  piece("inverse2",x-1,z+k+1,y-3,lower,"F")
  plate(x-1,z+k+4,y-1,2,4,tip)
  for _,u in ipairs({x-2,x+1}) do
    plate(u,z,y,1,k+2,lower)
    plate(u,z,y+1,1,k+2,shell)
  end
  box(x-2,z,y+2,4,k+2,3,shell)
  piece("wedgeBrickB",x-2,z+k+2,y+2,shell,"F")
  piece("wedgeBrickA",x,z+k+2,y+2,shell,"F")
  piece("keel",x-2,z+k,y+5,shell,"F")
  if k>0 then
    for _,u in ipairs({x-2,x+1}) do
      piece("curve",u,z+k-2,y+5,shell,"F")
      if k>2 then tile(u,z,y+5,1,k-2,shell) end
    end
    brick(x-1,z,y+5,2,k,shell)
  end
  if k==0 then piece("curve2",x-1,z,y+8,shell,"F")
  else
    if k>2 then tile(x-1,z,y+8,2,k-2,shell) end
    plate(x-1,z+k-2,y+8,2,2,shell)
    tile(x-1,z+k-2,y+9,2,1,shell)
    piece("bow2",x-1,z+k-1,y+8,shell,"F")
  end
  panel(x-1,z+k+6,y,"J",tip,3,function()
    brick(0,0,3,1,1,tip)
    piece("roll",0,0,3,tip,"F")
  end)
end

-- Symmetrical hinged tail with a four-wide root and a tapered, rounded tip.
function tailFan(x,z,y,n,color,accent)
  technique("balanced-fan")
  assert(n==8 or n==10 or n==12,"tail length 8, 10, or 12")
  local span=n-4
  panel(x-2,z,y,"D",color,45,function()
    plate(0,1-span,0,4,span,color)
    piece("wedgeA",0,1-n,0,color,"B")
    piece("wedgeB",2,1-n,0,color,"B")
    plate(1,1-n,1,2,n-2,color)
    tile(1,-1,1,2,2,color)
    for _,u in ipairs({0,3}) do
      if span>4 then tile(u,5-span,1,1,span-4,color) end
      piece("ridge",u,1-span,1,accent,"B")
      plate(u,2-span,1,1,2,color)
    end
    piece("bow2",1,1-n,2,color,"B")
    plate(1,3-n,2,2,2,color)
    tile(1,4-n,3,2,1,color)
    for r=5-n,-3,2 do tile(1,r,2,2,2,color) end
  end)
end
