#!/usr/bin/env python3
# Issue 26240: DRC skew / via_count markers keep only the last track of the connection
# (SetItems() in a loop in drc_test_provider_matched_length.cpp).
# usage: issue_26240.py [kicad-cli]   (default: kicad-cli-plus)
# Writes a small synthetic board (net A: 3 segments + 1 via) with a via_count rule into a temporary folder.
import json, os, subprocess, sys, tempfile

cli = sys.argv[1] if len(sys.argv) > 1 else "kicad-cli-plus"
d = tempfile.mkdtemp(prefix="issue26240_")
segs = "".join(
    '(segment (start %s) (end %s) (width 0.25) (layer "%s") (net 1) (uuid "00000000-0000-0000-0000-00000000000%d"))\n'
    % (a, b, l, i) for i, (a, b, l) in enumerate([("10 10", "20 10", "F.Cu"), ("20 10", "30 10", "F.Cu"), ("30 10", "40 10", "B.Cu")], 1))
pcb = """(kicad_pcb (version 20250114) (generator "repro") (generator_version "10.0")
(general (thickness 1.6)) (paper "A4")
(layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
(setup (pad_to_mask_clearance 0))
(net 0 "") (net 1 "A")
%s(via (at 30 10) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1) (uuid "00000000-0000-0000-0000-000000000009"))
)
""" % segs
open(os.path.join(d, "t.kicad_pcb"), "w").write(pcb)
open(os.path.join(d, "t.kicad_pro"), "w").write("{}")
open(os.path.join(d, "t.kicad_dru"), "w").write(
    '(version 1)\n(rule vc (condition "A.NetName == \'A\'") (constraint via_count (max 0)))\n')
out = os.path.join(d, "drc.json")
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"))  # no global library table: no slow library loading
subprocess.run([cli, "pcb", "drc", "--format", "json", "-o", out, os.path.join(d, "t.kicad_pcb")],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
rep = json.load(open(out))
v = [x for x in rep.get("violations", []) if x["type"] in ("too_many_vias", "via_count_out_of_range")]
if not v:
    print("ERROR: no via_count violation reported"); sys.exit(2)
n = len(v[0]["items"])
print("via_count marker items:", n, [i["description"] for i in v[0]["items"]])
# The JSON report lists at most two items of a marker (main and aux), so with the fix it shows 2;
# before the fix every SetItems() call replaced the previous one and only 1 is left.
print("REPRODUCED: only the last item is left on the marker" if n < 2 else "NOT_REPRODUCED (%d items on the marker; the JSON shows at most 2)" % n)
