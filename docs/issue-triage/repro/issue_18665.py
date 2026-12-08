#!/usr/bin/env python3
# Issue 18665: EasyEDA Pro board import turns a slot region (a FILL on the board outline layer 11)
# into a filled zone on Edge.Cuts instead of outline shapes.
# usage: kicad-python issue_18665.py   (the pcbnew module of the build under test on PYTHONPATH)
import json, os, subprocess, sys, tempfile, zipfile

if len(sys.argv) > 1 and sys.argv[1] == "--child":
    import pcbnew
    b = pcbnew.PCB_IO_MGR.Load(pcbnew.PCB_IO_MGR.EASYEDAPRO, sys.argv[2])
    ec = b.GetLayerID("Edge.Cuts")
    zones = [z for z in b.Zones() if z.GetLayer() == ec]
    shapes = [d for d in b.GetDrawings() if d.GetLayer() == ec]
    print("EDGE zones=%d shapes=%d" % (len(zones), len(shapes)))
    sys.exit(0)

d = tempfile.mkdtemp(prefix="issue18665_")
epro = os.path.join(d, "slot.epro")
project = {"pcbs": {"pcb1": "Board1"}, "footprints": {}, "devices": {}, "symbols": {}, "schematics": {}}
lines = [
    ["DOCTYPE", "PCB", "1.8"],
    ["HEAD", {"editorVersion": "2.1.0", "importFlag": 0}],
    # board outline: 2000 x 1000 mil rectangle
    ["POLY", "e1", 0, "", 11, 10, [0, 0, "L", 2000, 0, 2000, 1000, 0, 1000, 0, 0], 0],
    # slot region: a FILL on layer 11
    ["FILL", "e2", 0, "", 11, 0, 0, [[900, 400, "L", 1100, 400, 1100, 600, 900, 600]], 0],
]
with zipfile.ZipFile(epro, "w") as z:
    z.writestr("project.json", json.dumps(project))
    z.writestr("PCB/pcb1.epcb", "\n".join(json.dumps(l) for l in lines) + "\n")

env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))
p = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", epro], env=env,
                   capture_output=True, text=True)
out = [l for l in p.stdout.splitlines() if l.startswith("EDGE")]
print(out[0] if out else "", "exit", p.returncode)
if not out:
    print("ERROR"); print(p.stderr[-1500:]); sys.exit(2)
zones = int(out[0].split()[1].split("=")[1]); shapes = int(out[0].split()[2].split("=")[1])
if zones > 0:
    print("REPRODUCED: the slot region became %d zone(s) on Edge.Cuts" % zones)
elif shapes >= 5:  # 4 outline segments + the slot
    print("NOT_REPRODUCED: the slot region is an outline shape on Edge.Cuts")
else:
    print("ERROR: the slot region is missing"); sys.exit(2)
