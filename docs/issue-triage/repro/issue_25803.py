#!/usr/bin/env python3
# Issue 25803: SHAPE_ARC::Collide( SEG ) for arcs with a radius above INT_MAX / 2 (about 1.07 m) falls back
# to candidate points, but four of them are taken on the arc itself, so the test always "collides".
# usage: issue_25803.py [kicad-cli]   (default: kicad-cli-plus)
# Synthetic board: an arc track of net A, chord 200 mm and sagitta 4 mm (radius about 1.25 m), and a short
# track of net B (each ends on a pad of its net) inside the arc's bounding box but about 3.5 mm away from it. There must be no clearance error.
import json, os, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli-plus"
d = tempfile.mkdtemp(prefix="issue25803_")
pcb = """(kicad_pcb (version 20260206) (generator "repro") (generator_version "10.0")
(general (thickness 1.6)) (paper "A3")
(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
(setup (pad_to_mask_clearance 0))
(footprint "T" (layer "F.Cu") (uuid "00000000-0000-0000-0000-000000000111") (at 20 100)
  (property "Reference" "J1" (at 0 -2) (layer "F.SilkS") (uuid "00000000-0000-0000-0000-000000000112") (effects (font (size 1 1) (thickness 0.15))))
  (attr smd)
  (pad "1" smd circle (at 0 0) (size 0.5 0.5) (layers "F.Cu") (net "A") (uuid "00000000-0000-0000-0000-000000000113")))
(footprint "T" (layer "F.Cu") (uuid "00000000-0000-0000-0000-000000000121") (at 121 99.5)
  (property "Reference" "J2" (at 0 -2) (layer "F.SilkS") (uuid "00000000-0000-0000-0000-000000000122") (effects (font (size 1 1) (thickness 0.15))))
  (attr smd)
  (pad "1" smd circle (at 0 0) (size 0.5 0.5) (layers "F.Cu") (net "B") (uuid "00000000-0000-0000-0000-000000000123")))
(arc (start 20 100) (mid 120 96) (end 220 100) (width 0.25) (layer "F.Cu") (net "A") (uuid "00000000-0000-0000-0000-000000000001"))
(segment (start 120 99.5) (end 121 99.5) (width 0.25) (layer "F.Cu") (net "B") (uuid "00000000-0000-0000-0000-000000000002"))
)
"""
open(os.path.join(d, "t.kicad_pcb"), "w").write(pcb)
open(os.path.join(d, "t.kicad_pro"), "w").write("{}")
out = os.path.join(d, "drc.json")
env = dict(os.environ, LANG="C", LC_ALL="C", KICAD_CONFIG_HOME=os.path.join(d, "cfg"))  # no global library table
subprocess.run([cli, "pcb", "drc", "--format", "json", "--severity-all", "-o", out, os.path.join(d, "t.kicad_pcb")],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
rep = json.load(open(out))
v = [x for x in rep.get("violations", []) if x["type"] in ("clearance", "shorting_items", "tracks_crossing")]
for x in v:
    print(x["type"], ":", x["description"], [i["description"] for i in x["items"]])
print("REPRODUCED: a track 3.5 mm away from the large arc is reported" if v
      else "NOT_REPRODUCED (no clearance error between the arc and the far track)")
