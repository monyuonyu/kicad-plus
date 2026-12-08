#!/usr/bin/env python3
# Issue 24453: in a scaled board PDF the property pop-up / link areas of footprints are placed
# and sized as if the scale were 1 (iuToPdfUserSpace() in PDF_plotter.cpp ignored the plot scale
# and offset).
# usage: issue_24453.py [kicad-cli]   (default: kicad-cli-plus)
# Writes a small synthetic board with one footprint, plots F.Cu at scale 1 and scale 2 and
# compares the footprint's annotation rectangle (/Rect) with the drawn page content.
import os, re, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli-plus"
d = tempfile.mkdtemp(prefix="issue24453_")
U = "00000000-0000-0000-0000-0000000000%02d"
pcb = ('(kicad_pcb (version 20250114) (generator "repro") (generator_version "10.0")\n'
       '(general (thickness 1.6)) (paper "A4")\n'
       '(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (1 "F.Mask" user) (5 "F.SilkS" user) (25 "Edge.Cuts" user) (35 "F.Fab" user))\n'
       '(setup (pad_to_mask_clearance 0))\n(net 0 "")\n'
       '(footprint "Lib:TEST" (layer "F.Cu") (uuid "%s") (at 100 80)\n' % (U % 10)
       + ' (property "Reference" "U1" (at 0 -6 0) (layer "F.SilkS") (uuid "%s") (effects (font (size 1 1) (thickness 0.15))))\n' % (U % 11)
       + ' (property "Value" "TEST" (at 0 6 0) (layer "F.Fab") (uuid "%s") (effects (font (size 1 1) (thickness 0.15))))\n' % (U % 12)
       + ' (attr smd)\n'
       + ' (pad "1" smd rect (at -4 0) (size 2 2) (layers "F.Cu" "F.Mask") (uuid "%s"))\n' % (U % 20)
       + ' (pad "2" smd rect (at 4 0) (size 2 2) (layers "F.Cu" "F.Mask") (uuid "%s")))\n' % (U % 21)
       + '(gr_rect (start 80 60) (end 120 100) (stroke (width 0.1) (type solid)) (fill no) (layer "Edge.Cuts") (uuid "%s"))\n' % (U % 90)
       + ')\n')
pcbf = os.path.join(d, "t.kicad_pcb")
open(pcbf, "w").write(pcb)
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))  # no global library table


def rects(scale):
    out = os.path.join(d, "s%s.pdf" % scale)
    subprocess.run([cli, "pcb", "export", "pdf", "--mode-single", "--layers", "F.Cu", "--scale", str(scale),
                    "-o", out, pcbf], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    if not os.path.exists(out):
        print("ERROR: no PDF at scale", scale); sys.exit(2)
    data = open(out, "rb").read().decode("latin-1")
    r = [[float(v) for v in m.group(1).split()]
         for m in re.finditer(r"/Rect\s*\[\s*([-\d.\s]+?)\s*\]", data)]
    return r


r1, r2 = rects(1), rects(2)
if not r1 or not r2:
    print("ERROR: no annotation rectangles (property pop-ups) in the PDF"); sys.exit(2)
w = lambda r: abs(r[2] - r[0])
a, b = max(r1, key=w), max(r2, key=w)
print("footprint /Rect at scale 1: %s  width %.1f pt" % (["%.1f" % v for v in a], w(a)))
print("footprint /Rect at scale 2: %s  width %.1f pt" % (["%.1f" % v for v in b], w(b)))
ratio = w(b) / w(a)
print("width ratio %.2f (expected 2)" % ratio)
print("REPRODUCED: the pop-up area is not scaled" if abs(ratio - 2) > 0.2 else "NOT_REPRODUCED")
