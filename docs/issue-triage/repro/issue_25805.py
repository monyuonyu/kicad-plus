#!/usr/bin/env python3
# Issue 25805: Collide( SHAPE_RECT, SHAPE_CIRCLE ) reports the distance to the rectangle's edge as the
# actual clearance when the circle's centre is inside the rectangle (it overlaps: actual must be 0).
# usage: issue_25805.py [kicad-cli]   (default: kicad-cli-plus)
# Synthetic board: a 4 x 4 mm rectangular SMD pad on net A and a 0.6 mm round SMD pad of net B
# (another footprint) at the pad's centre.
# The copper clearance violation between them should say "actual 0.0000 mm".
import json, os, re, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli-plus"
d = tempfile.mkdtemp(prefix="issue25805_")
pcb = """(kicad_pcb (version 20260206) (generator "repro") (generator_version "10.0")
(general (thickness 1.6)) (paper "A4")
(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
(setup (pad_to_mask_clearance 0))
(footprint "T" (layer "F.Cu") (uuid "00000000-0000-0000-0000-000000000001") (at 50 50)
  (property "Reference" "U1" (at 0 -3) (layer "F.SilkS") (uuid "00000000-0000-0000-0000-000000000002") (effects (font (size 1 1) (thickness 0.15))))
  (attr smd)
  (pad "1" smd rect (at 0 0) (size 4 4) (layers "F.Cu") (net "A") (uuid "00000000-0000-0000-0000-000000000003")))
(footprint "T" (layer "F.Cu") (uuid "00000000-0000-0000-0000-000000000004") (at 50 50)
  (property "Reference" "U2" (at 0 3) (layer "F.SilkS") (uuid "00000000-0000-0000-0000-000000000005") (effects (font (size 1 1) (thickness 0.15))))
  (attr smd)
  (pad "1" smd circle (at 0 0) (size 0.6 0.6) (layers "F.Cu") (net "B") (uuid "00000000-0000-0000-0000-000000000006")))
)
"""
open(os.path.join(d, "t.kicad_pcb"), "w").write(pcb)
open(os.path.join(d, "t.kicad_pro"), "w").write("{}")
out = os.path.join(d, "drc.json")
env = dict(os.environ, LANG="C", LC_ALL="C", KICAD_CONFIG_HOME=os.path.join(d, "cfg"))  # no global library table: no slow library loading
subprocess.run([cli, "pcb", "drc", "--format", "json", "--severity-all", "-o", out, os.path.join(d, "t.kicad_pcb")],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
rep = json.load(open(out))
v = [x for x in rep.get("violations", []) if x["type"] in ("clearance", "shorting_items")
     and all("Pad" in i["description"] for i in x["items"])]
for x in v:
    print(x["type"], ":", x["description"])
acts = [float(m) for x in v for m in re.findall(r"actual (-?[\d.]+) mm", x["description"])]
if not v:
    print("ERROR: the overlapping pads are not reported at all"); sys.exit(2)
if not acts:
    # With actual 0 the clearance test reports the overlap of two nets as a short
    print("NOT_REPRODUCED (reported as %s, no positive actual value)" % ", ".join(x["type"] for x in v)); sys.exit(0)
print("REPRODUCED: overlapping pad reported with actual %.4f mm" % max(acts) if max(acts) > 0
      else "NOT_REPRODUCED (actual 0)")
