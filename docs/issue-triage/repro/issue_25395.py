#!/usr/bin/env python3
# Issue 25395: an arc track that ends inside a rectangular SMD pad is reported as unconnected
# (unconnected_items + dangling track). Collide( SHAPE_ARC, SHAPE_RECT ) measured against the pad outline
# and SHAPE_ARC::NearestPoints( SEG ) pushed the arc point half a track width past the outline, so the
# re-measured distance came back as a gap although the arc crosses the pad edge.
# usage: issue_25395.py [kicad-cli]   (default: kicad-cli-plus)
# Synthetic board with the geometry of the issue's attachment: a 0.5655 x 0.54 mm rect pad and a 0.254 mm
# arc track of the same net from (-0.7635, -0.3165) to (0.0005, 0) (the end is inside the pad).
import json, os, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli-plus"
d = tempfile.mkdtemp(prefix="issue25395_")
pcb = """(kicad_pcb (version 20260206) (generator "repro") (generator_version "10.0")
(general (thickness 1.6)) (paper "A4")
(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
(setup (pad_to_mask_clearance 0))
(gr_rect (start -5 -5) (end 5 5) (stroke (width 0.05) (type default)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-0000-0000-000000000005"))
(footprint "T" (layer "F.Cu") (uuid "00000000-0000-0000-0000-000000000001") (at 0 0)
  (property "Reference" "R1" (at 0 -1) (layer "F.Fab") (uuid "00000000-0000-0000-0000-000000000004") (effects (font (size 0.6 0.6))))
  (attr smd)
  (pad "1" smd rect (at 0 0) (size 0.5655 0.54) (layers "F.Cu") (net "TEST") (uuid "00000000-0000-0000-0000-000000000002")))
(arc (start -0.7635 -0.3165) (mid -0.350011 -0.234252) (end 0.0005 0) (width 0.254) (layer "F.Cu") (net "TEST")
  (uuid "00000000-0000-0000-0000-000000000003"))
)
"""
open(os.path.join(d, "t.kicad_pcb"), "w").write(pcb)
open(os.path.join(d, "t.kicad_pro"), "w").write("{}")
out = os.path.join(d, "drc.json")
env = dict(os.environ, LANG="C", LC_ALL="C", KICAD_CONFIG_HOME=os.path.join(d, "cfg"))  # no global library table
subprocess.run([cli, "pcb", "drc", "--format", "json", "--severity-all", "-o", out, os.path.join(d, "t.kicad_pcb")],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
rep = json.load(open(out))
unc = rep.get("unconnected_items", [])
for x in unc:
    print(x["type"], ":", x["description"], [i["description"] for i in x["items"]])
print("REPRODUCED: the arc ending inside the pad is unconnected (%d)" % len(unc) if unc
      else "NOT_REPRODUCED (arc and pad are connected)")
