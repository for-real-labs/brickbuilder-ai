-- Measuring jig only. Exact floor, axles, projected arches, glazing mounts and
-- roof moldings. Older saved coupe studies use proxy surfaces for unbuilt panels.
-- The Python caller supplies a frame c. No seats, dash trim, paint or lights.
c.study=true
local x,z,k,a,f=c.x,c.z,c.k,c.a,c.f
local p=c.passenger
local w=71
-- Measure the supported body on the very mounts the detailed build
-- will inherit. Keep doors, wheel lips, nose radius, hood and roof transitions.
-- Glass is opaque neutral gray here. There are no seats, lights or powertrain.
if p or c.coupe then
  section("shoulders")
  roadSides(c,w)
  section("glass")
  roadCabin(c,40,w,w,w,"L",function() end)
  section("bonnet")
  roadHood(c,false)
  section("nose")
  roadNose(c,w,8)
  section("tail")
  roadTail(c,"band",w,nil,w)
  return
end
-- Two-seat coupe.
section("sill and arch volume")
for _,r in ipairs({-1,1}) do
  local function at(offset,width) return x+(r>0 and offset or -offset-(width or 1)) end
  local side=r>0 and "R" or "L"
  local edge=at(8)
  for _,d in ipairs({a,f}) do
    for u=7,8 do piece("raisedArch",at(u),d-3,11,w,side) end
    face(edge,d-1,17,side,w,"wheelFlare",w)
    box(at(5,3),d-3,17,3,8,4,w)
    for _,off in ipairs({-3,3}) do box(edge,d+off,17,1,2,3,w) end
  end
  box(at(5,4),a+5,6,4,f-a-8,14,w)
  box(at(5,3),z+1,10,3,4,7,w)
  box(at(5,3),f+5,10,3,2,7,w)
  local sill=22
  box(at(6),z+13,20,1,k+23-(z+13),sill-20,w)
  box(at(7),z+13,20,1,f-z-16,2,w)
  box(at(6),z+14,sill,1,k+21-z-14,4,40)
  local hip=21
  box(at(6,2),z+2,17,2,12,hip-17,w)
  piece("bonnet",at(6,2),z+2,hip,w,"B")
  piece("sweep",at(6,2),z+6,hip,w,"F")
  box(at(5,4),f-3,21,4,5,2,w)
  for u=5,7,2 do piece("bonnet",at(u,2),f+2,20,w,"F") end
end
section("rear volume")
box(x-7,z-1,6,14,3,11,w)
box(x-5,z,17,10,3,4,w)
section("nose volume")
box(x-7,f+8,5,14,2,12,w)
box(x-8,f+7,10,16,1,8,w)
box(x-5,f+5,10,10,2,9,w)
box(x-5,k+30,17,10,f+2-k-30,5,w)
box(x-5,k+30,10,10,f+5-k-30,7,w)
for j=-5,3,2 do piece("bonnet",x+j,f+2,19,w,"F") end
section("cabin envelope")
roadCabin(c,40,71,71,71,"L",function() end)
