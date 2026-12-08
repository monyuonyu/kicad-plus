#!/usr/bin/env python3
# Issue 26244: XML netlist export is quadratic in the number of nodes on one net
# (wxXmlNode::AddChild() walks to the end of the child list on every call).
# usage: issue_26244.py [kicad-cli] [N]   (default: kicad-cli-plus, N=24000)
# Writes a synthetic schematic with N one-pin symbols all on one net and compares the time of
# the kicadxml export against orcadpcb2 (own writer, linear) for the same schematic.
import os, subprocess, sys, tempfile, time, uuid

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli-plus"
n = int(sys.argv[2]) if len(sys.argv) > 2 else 24000
d = tempfile.mkdtemp(prefix="issue26244_")
F = "(effects (font (size 1.27 1.27)))"
root = uuid.uuid4()
items = []
for i in range(n):
    x, y = 10.16 * (i % 100), 5.08 * (i // 100)
    items.append(f'''(symbol (lib_id "one") (at {x:.2f} {y:.2f} 0) (unit 1) (in_bom yes) (on_board yes) (uuid "{uuid.uuid4()}")
(property "Reference" "U{i + 1}" (at {x:.2f} {y:.2f} 0) {F})
(property "Value" "one" (at {x:.2f} {y:.2f} 0) {F})
(pin "1" (uuid "{uuid.uuid4()}"))
(instances (project "t" (path "/{root}" (reference "U{i + 1}") (unit 1)))))
(label "N" (at {x + 2.54:.2f} {y:.2f} 0) {F} (uuid "{uuid.uuid4()}"))
''')
sch = os.path.join(d, "t.kicad_sch")
open(sch, "w").write(f'''(kicad_sch (version 20250114) (generator "repro") (uuid "{root}") (paper "A0")
(lib_symbols (symbol "one" (in_bom yes) (on_board yes)
(property "Reference" "U" (at 0 2.54 0) {F})
(property "Value" "one" (at 0 5.08 0) {F})
(symbol "one_1_1"
(pin passive line (at 2.54 0 180) (length 2.54) (name "A" {F}) (number "1" {F})))))
{"".join(items)}(sheet_instances (path "/" (page "1"))))
''')
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))  # no global library table


def run(fmt):
    out = os.path.join(d, "out." + fmt)
    t = time.monotonic()
    subprocess.run([cli, "sch", "export", "netlist", "--format", fmt, "-o", out, sch],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    t = time.monotonic() - t
    if not os.path.exists(out):
        print("ERROR: no output for", fmt); sys.exit(2)
    return t


# Alternate the two formats (CPU clock may change over time) and keep the best of 2 each.
tx, to = [], []
for _ in range(2):
    tx.append(run("kicadxml"))
    to.append(run("orcadpcb2"))
x, o = min(tx), min(to)
nodes = open(os.path.join(d, "out.kicadxml")).read().count("<node ")
print("N=%d nodes in the XML: %d  kicadxml %.2fs  orcadpcb2 %.2fs  ratio %.2f" % (n, nodes, x, o, x / o))
if nodes != n:
    print("ERROR: expected %d nodes" % n); sys.exit(2)
# Both exports load the same schematic; a linear XML writer costs only a little more than orcadpcb2.
print("REPRODUCED: kicadxml is much slower than orcadpcb2" if x / o > 2.0 else "NOT_REPRODUCED")
