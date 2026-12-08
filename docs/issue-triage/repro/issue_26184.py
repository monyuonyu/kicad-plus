#!/usr/bin/env python3
# Issue 26184: ODB++ export lists copper-less "aperture" pads (paste-only / mask-only, no hole)
# as toeprints (pins) of the component.
# usage: issue_26184.py [kicad-cli]   (default: kicad-cli-plus)
# Writes a small synthetic board: U1 with two copper SMD pads, one paste-only pad and one
# mask-only pad, plus an NPTH hole (a mechanical pin, which must stay).
import glob, os, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli-plus"
d = tempfile.mkdtemp(prefix="issue26184_")
U = "00000000-0000-0000-0000-0000000000%02d"
pads = [
    ('"1" smd rect (at -1 0) (size 0.8 1) (layers "F.Cu" "F.Paste" "F.Mask")', 1),
    ('"2" smd rect (at 1 0) (size 0.8 1) (layers "F.Cu" "F.Paste" "F.Mask")', 2),
    ('"" smd rect (at 0 1) (size 0.5 0.5) (layers "F.Paste")', 3),
    ('"" smd rect (at 0 -1) (size 0.5 0.5) (layers "F.Mask")', 4),
    ('"" np_thru_hole circle (at 3 0) (size 1 1) (drill 1) (layers "*.Cu" "*.Mask")', 5),
]
fp = ('(footprint "Lib:TEST" (layer "F.Cu") (uuid "%s") (at 20 20)\n' % (U % 10)
      + ' (property "Reference" "U1" (at 0 -2.5 0) (layer "F.SilkS") (uuid "%s") (effects (font (size 1 1) (thickness 0.15))))\n' % (U % 11)
      + ' (property "Value" "TEST" (at 0 2.5 0) (layer "F.Fab") (uuid "%s") (effects (font (size 1 1) (thickness 0.15))))\n' % (U % 12)
      + ' (attr smd)\n'
      + "".join(' (pad %s (uuid "%s"))\n' % (p, U % (20 + n)) for p, n in pads)
      + ')\n')
pcb = ('(kicad_pcb (version 20250114) (generator "repro") (generator_version "10.0")\n'
       '(general (thickness 1.6)) (paper "A4")\n'
       '(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (13 "F.Paste" user) (15 "B.Paste" user) (1 "F.Mask" user) (3 "B.Mask" user)'
       ' (5 "F.SilkS" user) (7 "B.SilkS" user) (25 "Edge.Cuts" user) (35 "F.Fab" user))\n'
       '(setup (pad_to_mask_clearance 0))\n(net 0 "")\n'
       + fp
       + '(gr_rect (start 10 10) (end 30 30) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "%s"))\n' % (U % 90)
       + ')\n')
pcbf = os.path.join(d, "t.kicad_pcb")
open(pcbf, "w").write(pcb)
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))  # no global library table
out = os.path.join(d, "odb")
r = subprocess.run([cli, "pcb", "export", "odb", "--compression", "none", "-o", out, pcbf],
                   capture_output=True, text=True, env=env)
comps = glob.glob(os.path.join(out, "**", "comp_+_top", "components"), recursive=True)
if not comps:
    print("ERROR: no components file;", (r.stderr or r.stdout).strip()[:300]); sys.exit(2)
text = open(comps[0]).read()
top = [l for l in text.splitlines() if l.startswith("TOP ")]
for l in top:
    print("   ", l)
mask = glob.glob(os.path.join(out, "**", "layers", "f.mask", "features"), recursive=True)
paste = glob.glob(os.path.join(out, "**", "layers", "f.paste", "features"), recursive=True)
npads = lambda f: sum(1 for l in open(f[0]).read().splitlines() if l.startswith("P ")) if f else -1
print("toeprints: %d (expected 3: pads 1, 2 and the NPTH hole)  mask pads: %d  paste pads: %d"
      % (len(top), npads(mask), npads(paste)))
if npads(paste) < 3 or npads(mask) < 3:
    print("ERROR: the paste or mask openings are missing"); sys.exit(2)
print("REPRODUCED: aperture pads are listed as toeprints" if len(top) > 3 else
      "NOT_REPRODUCED" if len(top) == 3 else "ERROR: too few toeprints")
