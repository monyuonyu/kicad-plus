#!/usr/bin/env python3
# Issue 25640: the SPICE netlist writes a single quote / curly brace from a net name as is.
# ngspice reads '...' and {...} as parameter expressions, so the netlist cannot be loaded.
# usage: issue_25640.py [kicad-cli]
import os, re, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli"
d = tempfile.mkdtemp(prefix="issue25640_")

def sym(ref, x, label1, label2, n):
    return f"""
  (symbol (lib_id "Device:R") (at {x} 100 0) (unit 1) (in_bom yes) (on_board yes) (dnp no)
    (uuid "00000000-0000-0000-0000-0000000001{n}0")
    (property "Reference" "{ref}" (at {x+2} 100 0) (effects (font (size 1.27 1.27))))
    (property "Value" "1k" (at {x+4} 100 0) (effects (font (size 1.27 1.27))))
    (property "Footprint" "" (at {x} 100 0) (effects (font (size 1.27 1.27)) hide))
    (property "Datasheet" "" (at {x} 100 0) (effects (font (size 1.27 1.27)) hide))
    (pin "1" (uuid "00000000-0000-0000-0000-0000000001{n}1"))
    (pin "2" (uuid "00000000-0000-0000-0000-0000000001{n}2"))
    (instances (project "t" (path "/00000000-0000-0000-0000-000000000001" (reference "{ref}") (unit 1)))))
  (label "{label1}" (at {x} 96.19 0) (effects (font (size 1.27 1.27)) (justify left bottom))
    (uuid "00000000-0000-0000-0000-0000000002{n}1"))
  (label "{label2}" (at {x} 103.81 0) (effects (font (size 1.27 1.27)) (justify left bottom))
    (uuid "00000000-0000-0000-0000-0000000002{n}2"))
"""

sch = """(kicad_sch (version 20250114) (generator "repro") (generator_version "10.0")
  (uuid "00000000-0000-0000-0000-000000000001")
  (paper "A4")
  (lib_symbols
    (symbol "Device:R" (pin_numbers hide) (pin_names (offset 0)) (in_bom yes) (on_board yes)
      (property "Reference" "R" (at 2.032 0 90) (effects (font (size 1.27 1.27))))
      (property "Value" "R" (at 0 0 90) (effects (font (size 1.27 1.27))))
      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))
      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))
      (symbol "R_0_1"
        (rectangle (start -1.016 -2.54) (end 1.016 2.54) (stroke (width 0.254) (type default)) (fill (type none))))
      (symbol "R_1_1"
        (pin passive line (at 0 3.81 270) (length 1.27) (name "~" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
        (pin passive line (at 0 -3.81 90) (length 1.27) (name "~" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27))))))))
""" + sym("R1", 100, "test'quote", "GND", 1) + sym("R2", 120, "open{brace", "close}brace", 2) + """
  (sheet_instances (path "/" (page "1")))
)
"""
open(os.path.join(d, "t.kicad_sch"), "w").write(sch)
out = os.path.join(d, "t.cir")
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))
subprocess.run([cli, "sch", "export", "netlist", "--format", "spice", "-o", out,
                os.path.join(d, "t.kicad_sch")],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
if not os.path.exists(out):
    print("ERROR: no SPICE netlist written"); sys.exit(2)
lines = [l for l in open(out).read().splitlines() if re.match(r"R[12] ", l)]
print("\n".join(lines))
if len(lines) != 2:
    print("ERROR: expected the R1 and R2 lines"); sys.exit(2)
bad = [l for l in lines if re.search(r"['{}]", l)]
if bad:
    print("REPRODUCED: quote or brace in a SPICE node name:", bad)
else:
    print("NOT_REPRODUCED")
