#!/usr/bin/env python3
# Issue 25889: the IPC API UnpackPolyLine() (common/api/api_utils.cpp) closes the chain after
# adding the points, and SetClosed() drops a last point equal to the first one, so UpdateItems on a
# polygon that repeats its closing point loses that point (lib_footprint_mismatch afterwards).
# The API needs a running PCB editor, so this checks the function itself: it compiles
# issue_25889_unpack.cpp (next to this script) against a KiCad build tree and links it with the
# built libkicommon (or with api_utils.cpp from a source tree given as the 3rd argument).
# usage: issue_25889.py <kicad-source-dir> <kicad-build-dir> [<source-dir-with-the-api_utils.cpp-to-test>]
import json, os, shlex, subprocess, sys, tempfile

src, build = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
test_src = sys.argv[3] if len(sys.argv) > 3 else None
here = os.path.dirname(os.path.abspath(__file__))
d = tempfile.mkdtemp(prefix="issue25889_")
db = json.load(open(os.path.join(build, "compile_commands.json")))
orig = os.path.join(src, "common/api/api_utils.cpp")
e = [x for x in db if os.path.normpath(x["file"]) == orig][0]
args = shlex.split(e["command"])
i = args.index("-o"); del args[i:i + 2]
args = [a for a in args if a not in (orig, "-c", e["file"])]

def run(cmd):
    r = subprocess.run(cmd, cwd=e["directory"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if r.returncode:
        print("ERROR: build failed:", r.stderr[-2000:]); sys.exit(2)

objs = [os.path.join(d, "test.o")]
run(args + ["-w", "-c", os.path.join(here, "issue_25889_unpack.cpp"), "-o", objs[0]])
if test_src:
    objs.append(os.path.join(d, "api_utils.o"))
    run(args + ["-w", "-c", os.path.join(os.path.abspath(test_src), "common/api/api_utils.cpp"), "-o", objs[1]])
wx = subprocess.run(["wx-config", "--libs"], capture_output=True, text=True).stdout.split()
exe = os.path.join(d, "t")
run([args[0]] + objs + ["-o", exe,
     os.path.join(build, "common/libkicommon.so"), os.path.join(build, "api/libkiapi.so"),
     os.path.join(build, "libs/kimath/libkimath.a"), os.path.join(build, "thirdparty/clipper2/libclipper2.a"),
     os.path.join(build, "libs/core/libcore.a"), "-lprotobuf",
     "-Wl,-rpath," + os.path.join(build, "common") + ":" + os.path.join(build, "api")] + wx)
r = subprocess.run([exe], capture_output=True, text=True)
print(r.stdout, end="")
