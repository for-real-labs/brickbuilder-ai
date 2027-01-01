"""Short-lived sandbox. No Python object or callback enters the design environment."""

import json
import os
import resource
import sys
from pathlib import Path

from lupa.lua54 import LuaRuntime


def run(code, methods=None):
    if os.geteuid() == 0:
        raise RuntimeError("Unprivileged account required")
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    lua = LuaRuntime(register_eval=False, register_builtins=False, max_memory=24 * 1024 * 1024)
    # Only Lua scalars are allowed in the output stream. Never accept bytecode.
    program = lua.eval("""
    function(source,helpers)
      local output, used={},0
      local mathlib={}
      for k,v in pairs(math) do if k~='randomseed' then mathlib[k]=v end end
      math.randomseed(123,456)
      local env={math=mathlib,ipairs=ipairs,pairs=pairs,next=next,type=type,
          tonumber=tonumber,tostring=tostring,select=select,assert=assert,error=error,
          table={unpack=table.unpack,insert=table.insert,remove=table.remove,sort=table.sort,concat=table.concat},
          string={sub=string.sub,format=string.format,len=string.len,byte=string.byte,lower=string.lower,upper=string.upper}}
      for _,name in ipairs({'brick','plate','tile','piece','course','face','rosette','wheel','box','erase','ellipsoid','paint','section','finish','lattice','roofplane','fitStock','seatedFigure','editStudy','carryPayload','seatSection','graft','studyPlan','studyShift','studyRotate','studyWheel','studyJoint','studyMount','studyRemove','studyPrune','studyColor','studyLocal','studyPart','adaptFigure','tintRange','omitRange','fitLocal','reviewedModel','preferPart','flagMount'}) do
        env[name]=function(...)
          local n=select('#',...)
          while n>0 and select(n,...)==nil do n=n-1 end
          if n>12 or #output>=24000 then error('too many design commands',2) end
          local cmd={name}
          for i=1,n do
            local x=select(i,...)
            if type(x)=='string' then
              used=used+#x
              if #x>100 or used>450000 then error('text budget',2) end
            elseif type(x)~='number' or not (math.abs(x)<=100000) then
              error(name..' requires finite numbers or short strings',2)
            end
            cmd[i+1]=x
          end
          output[#output+1]=cmd
        end
      end
      local inside=false
      local function draw(x,z,y,dir,base,angle,fn,key)
          if type(fn)~='function' then error('panel requires a single drawing function',2) end
          if inside and (inside~='bearing' or key or angle~=0 or
             not (dir=='F' or dir=='B' or dir=='L' or dir=='R')) then
              error('Only fixed side panels can nest in a bearing',2)
          end
          if type(dir)~='string' or #dir>1 then error('bad panel direction',2) end
          for _,v in pairs({x,z,y,base,angle}) do
              if type(v)~='number' or not (math.abs(v)<=100000) then error('bad panel parameters',2) end
          end
          if not (x and z and y and base and angle) then error('missing panel parameter',2) end
          local parent=inside
          inside=key and 'bearing' or 'panel'
          output[#output+1]={'mount',x,z,y,dir,base,angle,key}
          fn()
          output[#output+1]={'endpanel'}
          inside=parent
          if #output>24000 then error('too many design commands',2) end
      end
      env.panel=function(x,z,y,dir,base,angle,fn)
          draw(x,z,y,dir,base,angle,fn)
      end
      env.bearing=function(key,x,z,y,dir,base,angle,fn)
          if type(key)~='string' or #key>100 then error('bad bearing key',2) end
          draw(x,z,y,dir,base,angle,fn,key)
      end
      local install=assert(load(helpers,'nature','t',env))
      -- Only the installed helper closures can mark a branch as used.
      local executed={}
      install(function(id) executed[id]=true end)
      local f,err=load(source,'design','t',env)
      if not f then error(err) end
      local ticks=0
      debug.sethook(function() ticks=ticks+1 if ticks>16000 then error('instruction budget') end end,'',10000)
      f()
      debug.sethook()
      return output,executed
    end""")
    helpers = ("nature.lua", "flora.lua", "plumage.lua", "vehicles.lua", "architecture.lua", "figure.lua")
    library = "local technique=...\n" + "\n".join(
        Path(__file__).with_name(f).read_text() for f in helpers
    )
    out, executed = program(code, library)
    if methods is not None:
        methods.extend(sorted(executed.keys()))
    return [
        [row[j] for j in range(1, len(row) + 1)] for row in (out[i] for i in range(1, len(out) + 1))
    ]


if __name__ == "__main__":
    try:
        methods = []
        commands = run(sys.stdin.read(160001), methods)
        print(json.dumps({"commands": commands, "methods": methods}, allow_nan=False))
    except BaseException as e:
        print(
            json.dumps(
                dict(error=(str(e).split("stack traceback")[0] or "Lua limits exceeded")[:280])
            )
        )
