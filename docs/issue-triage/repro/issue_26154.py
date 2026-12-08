#!/usr/bin/env python3
# Issue 26154: tabs and line breaks in the Value field are written as-is into the position
# (pick and place) file, so one footprint takes several lines or gains extra columns.
# usage: issue_26154.py [kicad-cli]   (default: kicad-cli-plus)
# Writes a small synthetic board (2 footprints, one Value with a tab and a line break).
import os, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli-plus"
d = tempfile.mkdtemp(prefix="issue26154_")


def fp(ref, val, x, n):
    return '''(footprint "Lib:R_0603" (layer "F.Cu") (uuid "00000000-0000-0000-0000-00000000000%d") (at %d 10)
 (property "Reference" "%s" (at 0 -1.5 0) (layer "F.SilkS") (uuid "00000000-0000-0000-0000-00000000001%d") (effects (font (size 1 1) (thickness 0.15))))
 (property "Value" "%s" (at 0 1.5 0) (layer "F.Fab") (uuid "00000000-0000-0000-0000-00000000002%d") (effects (font (size 1 1) (thickness 0.15))))
 (attr smd)
 (pad "1" smd rect (at -0.8 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask") (uuid "00000000-0000-0000-0000-00000000003%d"))
 (pad "2" smd rect (at 0.8 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask") (uuid "00000000-0000-0000-0000-00000000004%d")))
''' % (n, x, ref, n, val, n, n, n)


pcb = '''(kicad_pcb (version 20250114) (generator "repro") (generator_version "10.0")
(general (thickness 1.6)) (paper "A4")
(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (13 "F.Paste" user) (1 "F.Mask" user) (5 "F.SilkS" user) (25 "Edge.Cuts" user) (35 "F.Fab" user))
(setup (pad_to_mask_clearance 0))
(net 0 "")
''' + fp("R1", "10k\\t1%\\n0603", 10, 1) + fp("R2", "22k", 20, 2) + ")\n"
pcbf = os.path.join(d, "t.kicad_pcb")
open(pcbf, "w").write(pcb)
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))  # no global library table
bad = []
for fmt in ("ascii", "csv"):
    out = os.path.join(d, "t." + fmt)
    subprocess.run([cli, "pcb", "export", "pos", "--format", fmt, "--units", "mm", "-o", out, pcbf],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    if not os.path.exists(out):
        print("ERROR: no output for", fmt); sys.exit(2)
    text = open(out, newline="").read()
    rows = [l for l in text.split("\n") if l and not l.startswith("#") and not l.startswith("Ref,")]
    print("--- %s rows:" % fmt)
    for r in rows:
        print("   ", repr(r))
    r1 = [r for r in rows if "R1" in r]
    if not r1:
        print("ERROR: R1 missing in", fmt); sys.exit(2)
    if len(rows) != 2 or "\t" in text or "\r" in text or "0603" not in r1[0]:
        bad.append(fmt)
print("REPRODUCED: the R1 row is broken in %s" % ", ".join(bad) if bad else "NOT_REPRODUCED")
