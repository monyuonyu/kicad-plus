#!/bin/bash
# Issue 25250: creating a project from a template renames a folder of the DESTINATION path when it
# has the template's name (template "probe", new project /x/probe/projects/test -> files land in
# /x/test/projects/test). Project templates are only reachable from the KiCad project manager GUI
# (kicad-cli and the Python API have no entry point), so the repro is the QA case
# ProjectTemplate/DestinationParentWithTemplateNameKept added with the fix.
# usage: issue_25250.sh <path to qa_common>
# Note: the QA case only exists in a tree with the patch's test hunk; to show the bug before the
# fix, build qa_common with the test hunk applied but without the project_template.cpp hunk.
qa="${1:?usage: issue_25250.sh <qa_common>}"
out=$("$qa" --run_test=ProjectTemplate/DestinationParentWithTemplateNameKept 2>&1)
rc=$?
echo "$out" | tail -n 15
if echo "$out" | grep -q "Test setup error\|no test cases matching"; then
    echo "ERROR: the QA case is not in this qa_common"; exit 2
fi
if [ $rc -eq 0 ]; then echo NOT_REPRODUCED; else echo "REPRODUCED: template files written outside the new project folder"; fi
