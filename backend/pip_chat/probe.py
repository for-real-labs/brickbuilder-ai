"""Exercise the container's isolation and bundled assets before it accepts paid jobs."""

from pathlib import Path

from pip_agent.examples.premium_library import SetShelf

from .workspace import Workspace


def check():
    shelf = SetShelf(None)
    source = shelf.load(next(iter(shelf.paths)))
    files = Workspace({"refs/source.mpd": source})
    files.write("kit.py", Path(__file__).with_name("kit.py").read_text())
    files.run("""
from kit import Model, read
import os, socket
assert os.getuid() != 0 and os.getgid() != 0
assert not os.path.exists('/proc') and not os.path.exists('/app')
try:
    socket.socket()
except PermissionError:
    pass
else:
    raise RuntimeError('Unexpected socket access')
next(read('refs/source.mpd'))
model = Model()
model.add('3001', 4, 0, 0, 0)
model.save()
""")
    if "3001.dat" not in files.read("model.mpd"):
        raise RuntimeError("Workspace could not save placements")
    print(f"Pip Premium workspace ready with {len(shelf.paths)} reference sets", flush=True)


if __name__ == "__main__":
    check()
