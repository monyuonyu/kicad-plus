#!/usr/bin/env python3
# Issue 25180: `kicad-cli sch export python-bom` has no --variant option, so the legacy BOM XML
# can only be written for the base design.
# usage: issue_25180.py [kicad-cli] [netlist]   (default: kicad-cli-plus)
#   with "netlist" as the 2nd argument it checks `sch export netlist --format kicadxml --variant`
#   instead (issue 25119: the XML exporter ignored the variant).
# Writes a small synthetic schematic: R1 (Value 10k) with a variant "V1" that sets Value 22k and DNP.
import os, re, subprocess, sys, tempfile, uuid

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli-plus"
mode = sys.argv[2] if len(sys.argv) > 2 else "python-bom"
d = tempfile.mkdtemp(prefix="issue25180_")
F = "(effects (font (size 1.27 1.27)))"
root = uuid.uuid4()
sch = os.path.join(d, "t.kicad_sch")
open(sch, "w").write(f'''(kicad_sch (version 20250114) (generator "repro") (uuid "{root}") (paper "A4")
(lib_symbols (symbol "R" (in_bom yes) (on_board yes)
(property "Reference" "R" (at 0 2.54 0) {F})
(property "Value" "R" (at 0 5.08 0) {F})
(symbol "R_1_1"
(pin passive line (at 0 -2.54 90) (length 1.27) (name "~" {F}) (number "1" {F}))
(pin passive line (at 0 2.54 270) (length 1.27) (name "~" {F}) (number "2" {F})))))
(symbol (lib_id "R") (at 50.8 50.8 0) (unit 1) (in_bom yes) (on_board yes) (uuid "{uuid.uuid4()}")
(property "Reference" "R1" (at 50.8 45 0) {F})
(property "Value" "10k" (at 50.8 55 0) {F})
(pin "1" (uuid "{uuid.uuid4()}")) (pin "2" (uuid "{uuid.uuid4()}"))
(instances (project "t" (path "/{root}" (reference "R1") (unit 1)
 (variant (name "V1") (dnp yes) (field (name "Value") (value "22k")))))))
(sheet_instances (path "/" (page "1"))))
''')
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))  # no global library table
out = os.path.join(d, "out.xml")
if mode == "netlist":
    cmd = [cli, "sch", "export", "netlist", "--format", "kicadxml", "--variant", "V1", "-o", out, sch]
else:
    cmd = [cli, "sch", "export", "python-bom", "--variant", "V1", "-o", out, sch]
r = subprocess.run(cmd, capture_output=True, text=True, env=env)
if not os.path.exists(out):
    msg = (r.stderr or r.stdout).strip().splitlines()
    print("exit %d: %s" % (r.returncode, msg[0] if msg else ""))
    print("REPRODUCED: --variant is not accepted" if r.returncode != 0 else "ERROR: no output")
    sys.exit(0 if r.returncode != 0 else 2)
xml = open(out).read()
comp = re.search(r'<comp ref="R1">.*?</comp>', xml, re.S)
if not comp:
    print("ERROR: R1 not in the output"); sys.exit(2)
# Look at the flat fields only, not at the per-variant differences listed under <variants>.
flat = re.sub(r"<variants>.*?</variants>", "", comp.group(0), flags=re.S)
value = re.search(r"<value>(.*?)</value>", flat).group(1)
dnp = re.search(r'<property name="dnp"', flat) is not None
print("R1 value: %s  dnp: %s" % (value, dnp))
print("REPRODUCED: the variant was ignored" if value != "22k" or not dnp else "NOT_REPRODUCED")
