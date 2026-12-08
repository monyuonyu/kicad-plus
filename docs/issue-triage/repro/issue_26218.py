#!/usr/bin/env python3
# Issue 26218: the IPC-2581 export writes control characters (U+0002 from a datasheet title pasted
# into a field) into XML attributes, and the file is not well-formed XML.
# usage: issue_26218.py [kicad-cli]   (default: kicad-cli-plus)
import os, subprocess, sys, tempfile
import xml.etree.ElementTree as ET

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli-plus"
d = tempfile.mkdtemp(prefix="issue26218_")
pcb = """(kicad_pcb (version 20260206) (generator "repro") (generator_version "10.0")
(general (thickness 1.6)) (paper "A4")
(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
(setup (pad_to_mask_clearance 0))
(footprint "Repro:R_0603" (layer "F.Cu") (uuid "00000000-0000-0000-0000-000000000001") (at 10 10)
  (property "Reference" "R1" (at 0 -1.5 0) (layer "F.SilkS") (uuid "00000000-0000-0000-0000-000000000002") (effects (font (size 1 1) (thickness 0.15))))
  (property "Value" "10k" (at 0 1.5 0) (layer "F.Fab") (uuid "00000000-0000-0000-0000-000000000003") (effects (font (size 1 1) (thickness 0.15))))
  (property "Description" "RES 10K OHM 1%\x020603" (at 0 0 0) (layer "F.Fab") (hide yes) (uuid "00000000-0000-0000-0000-000000000004") (effects (font (size 1 1) (thickness 0.15))))
  (pad "1" smd rect (at -0.8 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask") (uuid "00000000-0000-0000-0000-000000000005"))
  (pad "2" smd rect (at 0.8 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask") (uuid "00000000-0000-0000-0000-000000000006"))
)
(gr_rect (start 0 0) (end 20 20) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "00000000-0000-0000-0000-000000000007"))
)
"""
open(os.path.join(d, "t.kicad_pcb"), "w").write(pcb)
out = os.path.join(d, "t.xml")
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))
subprocess.run([cli, "pcb", "export", "ipc2581", "-o", out, os.path.join(d, "t.kicad_pcb")],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
if not os.path.exists(out):
    print("ERROR: no IPC-2581 file written"); sys.exit(2)
try:
    root = ET.parse(out).getroot()
except ET.ParseError as e:
    print("REPRODUCED: the IPC-2581 file is not well-formed XML:", e); sys.exit(0)
desc = [e.get("description") for e in root.iter() if e.tag.endswith("BomItem")]
print("BomItem description:", desc)
print("NOT_REPRODUCED")
