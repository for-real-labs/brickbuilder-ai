-- Exhibition bases. The origin is the intersection of four central studs.
-- Quarter plates have one empty corner. Lap all four seams on the upper floor.
function plinth(x,z,y,w,d,edge,band,top)
  assert(w%2==0 and d%2==0 and w>=10 and d>=8 and w<=32 and d<=28,"even base 10..32 by 8..28")
  local a,b=x-w//2,z-d//2
  edge,band,top=edge or 0,band or 191,top or 288
  for j=0,2 do
    local c=j==1 and band or edge
    piece("round3",a,b,y+j,c,"F")
    piece("round3",a+w-3,b,y+j,c,"L")
    piece("round3",a,b+d-3,y+j,c,"R")
    piece("round3",a+w-3,b+d-3,y+j,c,"B")
    if j==1 then
      box(a,b+3,y+j,w,d-6,1,c)
      for _,v in ipairs({b,b+d-3}) do box(a+3,v,y+j,w-6,3,1,c) end
    else
      box(a+3,b,y+j,w-6,d,1,c)
      for _,u in ipairs({a,a+w-3}) do box(u,b+3,y+j,3,d-6,1,c) end
    end
  end
  local function trim(u,v,n,dx,dz)
    for _,k in ipairs({8,6,4,2}) do
      while n>=k do
        tile(u,v,y+3,1+(k-1)*dx,1+(k-1)*dz,edge)
        u,v,n=u+k*dx,v+k*dz,n-k
      end
    end
  end
  for _,v in ipairs({b,b+d-1}) do trim(a+2,v,w-4,1,0) end
  for _,u in ipairs({a,a+w-1}) do trim(u,b+2,d-4,0,1) end
  for _,o in ipairs({{a,b,1,1,"L"},{a+w-1,b,-1,1,"B"},
                    {a,b+d-1,1,-1,"F"},{a+w-1,b+d-1,-1,-1,"R"}}) do
    piece("quarter",o[1]+o[3],o[2],y+3,edge,o[5])
    piece("quarter",o[1],o[2]+o[4],y+3,edge,o[5])
  end
  -- Cross the seams between the rounded corners and the central plate.
  for _,v in ipairs({b+1,b+d-3}) do
    plate(a+1,v,y+3,4,2,top)
    plate(a+w-5,v,y+3,4,2,top)
  end
  if w>10 then
    for _,v in ipairs({b+1,b+d-3}) do box(a+5,v,y+3,w-10,2,1,top) end
  end
  box(a+1,b+3,y+3,w-2,d-6,1,top)
  return y+4
end

-- A low cluster of leaves and flowers on flat ground. A plain 4x3 stud patch
-- is sufficient. The empty outer corner is available for contouring the floor.
function flowerbed(x,z,y,petal,heart,side)
  local s=side=="L" and -1 or 1
  local a=x+(s<0 and 3 or 0)
  local u=a
  local b=a+3*s
  blossom(u,z+1,y,petal,heart)
  piece("trefoil",b,z,y,2,s>0 and "F" or "R")
  piece("flower",b,z,y+1,heart)
  piece("round",b,z+2,y,288)
  piece("flower",b,z+2,y+1,petal)
  piece("dot",b,z+2,y+2,heart)
end

-- An asymmetric branch balanced on a hollow-free fork. The two-stud-wide
-- saddle remains uninterrupted through the middle for wrapping toes.
function bough(x,z,y,h,hand,wood,leaf,bloom,accent)
  technique("flowering-bough")
  assert(hand=="L" or hand=="R","bough requires tall end L or R")
  assert(h>=16 and h<=36,"bough height 16..36 plates")
  local t=y+h
  local sign=hand=="R" and 1 or -1
  local function col(i,w) return x+(sign==1 and i or -i-w) end
  local dir=sign==1 and "L" or "R"
  wood,leaf=wood or 70,leaf or 288
  bloom,accent=bloom or 5,accent or 14
  -- Splayed buttresses and overlapping shoulders.
  plate(x-3,z-2,y,6,4,wood)
  for _,u in ipairs({x-3,x+1}) do brick(u,z-2,y+1,2,4,wood) end
  brick(x-1,z-2,y+1,2,4,wood)
  plate(x-3,z-2,y+4,6,4,wood)
  for _,u in ipairs({x-3,x+2}) do
    piece("bow",u,z-1,y+5,wood,"F")
    piece("round",u,z-2,y+5,leaf)
    piece("flower",u,z-2,y+6,accent)
  end
  box(x-2,z-2,y+5,4,4,h-11,wood)
  face(col(-1,1),z+1,y+6,"F",wood,"bud",2,bloom,0)
  plate(x-1,z-1,t-6,2,2,wood)
  plate(x-1,z-1,t-5,2,2,wood)
  plate(x-1,z-1,t-4,2,2,wood)
  -- A central tie extends across the root of each side branch.
  for _,u in ipairs({x-8,x}) do plate(u,z-1,t-3,8,2,wood) end
  plate(x-6,z-1,t-2,12,2,wood)
  for _,u in ipairs({x-8,x+6}) do plate(u,z-1,t-2,2,2,wood) end
  for _,u in ipairs({x-8,x}) do plate(u,z-1,t-1,8,2,wood) end
  -- Two differently sized offshoots at the underside.
  brick(col(4,3),z-1,t-6,3,2,wood)
  face(col(4,1),z,t-6,"F",wood,"bud",2,accent,0)
  brick(col(-7,3),z-1,t-6,3,2,wood)
  face(col(-5,1),z,t-6,"F",wood,"bud",2,bloom,0)
  -- Short cut limb, lighter end grain and a drooping spray.
  local u=col(-8,1)
  face(u,z-1,t-5,dir,wood,"port",wood,19,0)
  plate(col(-8,4),z-1,t,4,2,wood)
  brick(col(-8,2),z-1,t+1,2,2,wood)
  face(col(-8,1),z,t+1,"F",wood,"daisy",13,accent,0)
  plate(col(-8,2),z-1,t+4,2,2,wood)
  tile(col(-8,2),z,t+5,2,1,wood)
  brick(col(-8,2),z-1,t+5,2,1,wood)
  brick(col(-8,2),z-1,t+8,2,1,wood)
  piece("palm",col(-8,2),z-1,t+11,leaf,dir)
  piece("trefoil",col(-8,1),z-1,t+12,2,sign==1 and "F" or "L")
  piece("flower",col(-8,1),z-1,t+13,bloom)
  -- Tall offset fork with a face-mounted bloom.
  plate(col(4,4),z-1,t,4,2,wood)
  brick(col(6,2),z-1,t+1,2,2,wood)
  plate(col(6,3),z-1,t+4,3,2,wood)
  brick(col(7,2),z-1,t+5,2,2,wood)
  face(col(7,1),z,t+5,"F",wood,"orchid",bloom,26,accent)
  plate(col(7,2),z-1,t+8,2,2,wood)
  tile(col(7,2),z,t+9,2,1,wood)
  plate(col(7,2),z-1,t+9,2,1,wood)
  piece("blade",col(7,2),z-1,t+10,2,hand)
  piece("canopy",col(8,1),z-1,t+11,2,dir)
  return t
end
