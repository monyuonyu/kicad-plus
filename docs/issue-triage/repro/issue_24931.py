#!/usr/bin/env python3
# Issue 24931: a bus passes through several instances of one sub-sheet; each instance shorts
# IN.barN to OUT.bar(5-N) with local labels.  The connectors at both ends of the chain should be
# joined pin k <-> pin 5-k (chain J1->J2 with named intermediate buses, J3->J4 without).
# usage: issue_24931.py <kicad-cli> <path to bus_test.kicad_sch from the issue's bus_test.zip>
#   attachment: https://gitlab.com/-/project/15502567/uploads/389e018579e7f3bcbafb21c051c79bea/bus_test.zip
import os, shutil, subprocess, sys, tempfile
import xml.etree.ElementTree as ET

if len(sys.argv) < 3:
    print("usage: issue_24931.py <kicad-cli> <bus_test.kicad_sch>"); sys.exit(2)
cli, src = sys.argv[1], os.path.abspath(sys.argv[2])
d = tempfile.mkdtemp(prefix="issue24931_")
proj = os.path.join(d, "p")
shutil.copytree(os.path.dirname(src), proj)
sch = os.path.join(proj, os.path.basename(src))
out = os.path.join(d, "n.xml")
env = dict(os.environ, KICAD_CONFIG_HOME=os.path.join(d, "cfg"), LANG="C", LC_ALL="C")
subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", out, sch],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
if not os.path.exists(out):
    print("ERROR: no netlist written"); sys.exit(2)
net_of = {}
for n in ET.parse(out).getroot().iter("net"):
    for node in n.iter("node"):
        net_of[(node.get("ref"), node.get("pin"))] = n.get("name")
bad = []
for a, b in (("J1", "J2"), ("J3", "J4")):
    for k in range(1, 5):
        na, nb = net_of.get((a, str(k))), net_of.get((b, str(5 - k)))
        ok = na is not None and na == nb
        print(f"{a}.{k} ({na})  <->  {b}.{5 - k} ({nb})  {'ok' if ok else 'BROKEN'}")
        if not ok:
            bad.append(f"{a}.{k}-{b}.{5 - k}")
if bad:
    print("REPRODUCED: connections lost through the bus chain:", ", ".join(bad))
else:
    print("NOT_REPRODUCED")
