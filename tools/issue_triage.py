#!/usr/bin/env python3
"""The ledger of upstream KiCad issues and merge requests examined for kicad-plus: every one looked at,
taken or not, with the reason (docs/issue-triage/ledger.jsonl, one JSON object a line; the latest line
of an issue or MR wins). Writes docs/issue-triage/README.md from it.

usage: issue_triage.py add '{"issue": 12345, ...}'   add (or update) one issue  ({"mr": 2904, ...} for an MR)
       issue_triage.py add-file rows.jsonl            add many (one object a line)
       issue_triage.py render                         write README.md
       issue_triage.py stats                          counts per verdict and the coverage
Fields: issue | mr, title, area, date (examined), stage (選別 / 再現 / 修正 / 取り込み済み),
verdict (取り込む / 見送り / 保留 / 本家で直っている / うちで直っている), reason (日本語), version (the build checked),
repro (a file in docs/issue-triage/repro, or ""), commit (the fix on the `local` branch, or ""), patch (patches/10.0.6 number, or "")
The coverage (open issues and MRs at the snapshot) is read from docs/issue-triage/.progress.json."""
import json
import os
import sys

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "issue-triage")
LEDGER = os.path.join(HERE, "ledger.jsonl")
PROGRESS = os.path.join(HERE, ".progress.json")
FIELDS = ("issue", "mr", "title", "area", "date", "stage", "verdict", "reason", "version", "repro", "commit", "patch")
VERDICTS = ("取り込む", "見送り", "保留", "本家で直っている", "うちで直っている")
STAGES = ("選別", "再現", "修正", "取り込み済み")
GITLAB = "https://gitlab.com/kicad/code/kicad/-/"


def key(d):
    return ("mr", int(d["mr"])) if "mr" in d else ("issue", int(d["issue"]))


def load():
    out = {}
    if os.path.exists(LEDGER):
        for line in open(LEDGER, encoding="utf-8"):
            if line.strip():
                d = json.loads(line)
                out[key(d)] = {**out.get(key(d), {}), **d}
    return out


def check(entry):
    unknown = set(entry) - set(FIELDS)
    if unknown:
        raise SystemExit("unknown fields: %s" % sorted(unknown))
    if ("issue" in entry) == ("mr" in entry) or not entry.get("reason"):
        raise SystemExit("one of issue/mr, and reason, are required: %r" % entry)
    if entry.get("verdict") and entry["verdict"] not in VERDICTS:
        raise SystemExit("verdict is one of %s: %r" % (VERDICTS, entry))
    if entry.get("stage") and entry["stage"] not in STAGES:
        raise SystemExit("stage is one of %s: %r" % (STAGES, entry))
    if "/home/" in json.dumps(entry, ensure_ascii=False):
        raise SystemExit("no local home paths in the public ledger: %r" % entry)


def add(entries):
    for e in entries:
        check(e)
    with open(LEDGER, "a", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def counts(rows):
    c = {}
    for d in rows:
        c[d.get("verdict", "保留")] = c.get(d.get("verdict", "保留"), 0) + 1
    return "、".join("%s %d" % (k, c[k]) for k in VERDICTS if k in c)


def progress():
    return json.load(open(PROGRESS, encoding="utf-8")) if os.path.exists(PROGRESS) else {}


def esc(s):
    return str(s or "").replace("|", "\\|").replace("\n", " ")


def table(rows, kind):
    out = ["| %s | 分野 | 判定 | 段階 | 理由 | 確かめた版 | 再現 | 修正 |" % ("issue" if kind == "issue" else "MR"),
           "|---|---|---|---|---|---|---|---|"]
    for d in rows:
        n = int(d[kind])
        link = "[#%d](%sissues/%d)" % (n, GITLAB, n) if kind == "issue" else "[!%d](%smerge_requests/%d)" % (n, GITLAB, n)
        repro = "[%s](repro/%s)" % (d["repro"], d["repro"]) if d.get("repro") else ""
        fix = " ".join(x for x in (d.get("commit", ""), ("パッチ %s" % d["patch"]) if d.get("patch") else "") if x)
        out.append("| %s %s | %s | %s | %s | %s | %s | %s | %s |" % (
            link, esc(d.get("title")), esc(d.get("area")), d.get("verdict", ""), d.get("stage", ""),
            esc(d.get("reason")), esc(d.get("version")), repro, esc(fix)))
    return out


def order(d):
    return (VERDICTS.index(d["verdict"]) if d.get("verdict") in VERDICTS else 9, -int(d.get("issue", d.get("mr", 0))))


def stats():
    led = load()
    issues = [d for k, d in led.items() if k[0] == "issue"]
    mrs = [d for k, d in led.items() if k[0] == "mr"]
    p = progress()
    oi, om = set(p.get("open_issues", [])), set(p.get("open_mrs", []))
    seen_i = sum(1 for d in issues if int(d["issue"]) in oi)
    seen_m = sum(1 for d in mrs if int(d["mr"]) in om)
    return issues, mrs, p, seen_i, seen_m


def render():
    issues, mrs, p, seen_i, seen_m = stats()
    issues.sort(key=order)
    mrs.sort(key=order)
    lines = [
        "# 本家 KiCad の issue と MR の仕分け",
        "",
        "本家 KiCad（[gitlab.com/kicad/code/kicad](https://gitlab.com/kicad/code/kicad)）で開いたままの不具合の報告とマージリクエスト（MR）を、"
        "この改良版（KiCad 10.0.6 ＋ `patches/10.0.6/`）で確かめて、直して取り込むかを決めた記録。",
        "取り込んだものも見送ったものも、全部その理由を残す（正本は `ledger.jsonl`、この表は `tools/issue_triage.py render` で作る）。",
        "再現は `repro/issue_<番号>.*`（REPRODUCED か NOT_REPRODUCED を出す。基板などのファイルは引数で渡す）。",
        "",
        "段階: 選別＝題・本文・ラベルを読んで決めた／再現＝この版で動かして決めた／修正＝直した（`patches/10.0.6/` に入れた）。",
        "判定: 取り込む・見送り・保留・本家で直っている（本家の master か 10.0 の枝で直っている。多くは 10.0.6 より後の修正で、理由に版を書く。10.0.6 に既に入っていて本家で閉じ忘れているものもここ）・"
        "うちで直っている（本家ではまだ起きるが、この改良版の前からのパッチで直っている）。",
        "「取り込む」は直したもの（段階が修正・取り込み済み）か、直している途中のものだけ。直す価値はあるがすぐには直さないものは保留にして、理由にそう書く。",
        "",
        "本家への書き込み（コメント・MR・issue）はしていない。本家へ返す文面は本人が書く。",
        "",
        "本家の issue が無い、うちで見つけた不具合の候補は [local-findings.md](local-findings.md)。",
        "",
        "見た issue: %d 件 / 開いている %d 件（%s 時点）（%s）" % (seen_i, len(p.get("open_issues", [])), p.get("snapshot", "?"), counts(issues)),
        "",
        "見た MR: %d 件 / 開いている %d 件（%s）" % (seen_m, len(p.get("open_mrs", [])), counts(mrs)),
        "",
        "## MR",
        "",
    ] + table(mrs, "mr") + ["", "## issue", ""] + table(issues, "issue")
    open(os.path.join(HERE, "README.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("%d issues, %d MRs -> %s" % (len(issues), len(mrs), os.path.join(HERE, "README.md")))


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "add":
        add([json.loads(sys.argv[2])])
    elif len(sys.argv) >= 3 and sys.argv[1] == "add-file":
        add([json.loads(l) for l in open(sys.argv[2], encoding="utf-8") if l.strip()])
    elif len(sys.argv) == 2 and sys.argv[1] == "render":
        render()
    elif len(sys.argv) == 2 and sys.argv[1] == "stats":
        issues, mrs, p, si, sm = stats()
        print("issues %d / %d (%s); MRs %d / %d (%s)" % (si, len(p.get("open_issues", [])), counts(issues), sm, len(p.get("open_mrs", [])), counts(mrs)))
    else:
        raise SystemExit(__doc__)
