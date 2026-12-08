#!/usr/bin/env python3
# Issue 25817: EasyEDA Pro ParseJsonLines() turns an empty line into a null JSON record; the .efoo
# footprint loader calls at(0) on it and throws, so a footprint file that ends with a newline
# (or has a blank line) cannot be loaded.
# usage: kicad-python issue_25817.py   (the pcbnew module of the build under test on PYTHONPATH)
import os, subprocess, sys, tempfile

if len(sys.argv) > 1 and sys.argv[1] == "--child":
    import pcbnew
    io = pcbnew.PCB_IO_MGR.FindPlugin(pcbnew.PCB_IO_MGR.EASYEDAPRO)
    try:
        fp = io.FootprintLoad(sys.argv[2], "R_TEST")
    except Exception as e:
        print("EXC", type(e).__name__, str(e)[:200]); sys.exit(3)
    print("LOADED", fp is not None, len(fp.Pads()) if fp else -1)
    sys.exit(0)

d = tempfile.mkdtemp(prefix="issue25817_")
path = os.path.join(d, "R_TEST.efoo")
lines = [
    '["DOCTYPE","FOOTPRINT","1.8"]',
    '["HEAD",{"originX":0,"originY":0,"version":"2.0.0","maxId":3}]',
    '["PAD","e1",0,"",1,"1",-40,0,0,null,["RECT",30,35,0],[],0,0,null,1,0,2,2,0,0,0,null,null,null,null,[]]',
    '',  # blank line in the middle
    '["PAD","e2",0,"",1,"2",40,0,0,null,["RECT",30,35,0],[],0,0,null,1,0,2,2,0,0,0,null,null,null,null,[]]',
]
open(path, "w").write("\n".join(lines) + "\n")  # and a trailing newline
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))
p = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", path], env=env,
                   capture_output=True, text=True)
out = p.stdout.strip()
print(out, "exit", p.returncode)
if p.returncode == 0 and out.startswith("LOADED True"):
    print("NOT_REPRODUCED: the footprint loaded")
elif p.returncode == 3 or p.returncode < 0 or "null" in (p.stdout + p.stderr):
    print("REPRODUCED: loading a .efoo with blank lines failed")
    print(p.stderr[-500:])
else:
    print("ERROR"); print(p.stderr[-1500:]); sys.exit(2)
