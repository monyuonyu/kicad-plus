#!/usr/bin/env python3
"""
kicad-plus review: 新しい版を 1 回で確認して、報告を 1 枚にまとめる(ローカル道具、2026-09-25)

  kicad-plus review <新しい版> [前の版] [--sim 手順.toml ...] [--runs N] [--out 出力フォルダ]

  版の指定: フォルダ(中の .kicad_pro を探す)か、.kicad_pro / .kicad_sch / .kicad_pcb のどれか
  やること: ERC、DRC(回路図との不一致つき)、3D 画像、
            前の版があれば 部品表の差分・接続の差分・製造データの差分(層ごとの画像)・3D の差分、
            --sim の手順ごとに回路シミュレーション(新しい版の回路図で。部品の定格チェックつき)
  出力: <出力フォルダ>/報告.md と、その下に各結果
"""
import argparse, collections, datetime, json, re, subprocess, sys
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import klint  # noqa: E402
import kwork  # noqa: E402
from schnet import bom_diff, check_list, erc, net_diff, netlist, run  # noqa: E402



def find_design(p):
    """フォルダかファイル → (回路図, 基板)"""
    p = Path(p).resolve()
    if p.is_dir():
        pros = [x for x in p.glob("*.kicad_pro")]
        if len(pros) != 1:
            pcbs = list(p.glob("*.kicad_pcb"))
            if len(pcbs) != 1:
                print(f"{p} に設計が 1 つに決まらない(.kicad_pro {len(pros)} 個、.kicad_pcb {len(pcbs)} 個)。ファイルで指定して", file=sys.stderr)
                sys.exit(2)
            p = pcbs[0]
        else:
            p = pros[0]
    # 名前に点があってもそのまま（「基板 v1.2」の拡張子を 2 回外すと「基板 v1」という別の基板を見た）
    sch, pcb = p.with_suffix(".kicad_sch"), p.with_suffix(".kicad_pcb")
    if not sch.exists() and not pcb.exists():
        print(f"設計（.kicad_sch・.kicad_pcb）がない: {p}", file=sys.stderr)
        sys.exit(2)
    return (sch if sch.exists() else None), (pcb if pcb.exists() else None)


def drc(pcb, t):
    out = t / "drc.json"
    run(["kicad-cli-plus", "pcb", "drc", "--schematic-parity", "--format", "json", "-o", str(out), str(pcb)])
    if not out.exists():
        return None
    d = json.loads(out.read_text())
    import kdrc   # ネット名の書き方だけの違い（「/」と {slash}）は参考に
    kdrc.mark_spelling(d)
    import sx     # 部品のライブラリ由来（1 つのフットプリントの中だけの違反）は、drc・fab と同じく要確認に数えない
    tree = sx.read(pcb)
    kdrc.load_net_names(tree)
    kdrc.load_owners(tree)
    lib = kdrc.split_library(d)
    r = {k: check_list(k, d.get(k, [])) for k in ("violations", "unconnected_items", "schematic_parity")}
    if any(v["type"] == kdrc.SPELLING for v in d.get("schematic_parity", [])):
        r["schematic_parity"][1].append(f"- {kdrc.SPELLING}: {kdrc.SPELLING_NOTE}")
    if lib:
        s, lines, n = r["violations"]
        refs = collections.Counter(v["footprint"] for v in lib)
        lines = lines + [f"- 部品のライブラリ由来（参考。1 つのフットプリントの中だけの違反で、基板の側では直せない）: "
                         + "、".join(f"{k} {c} 件" for k, c in refs.most_common(8))]
        r["violations"] = (f"{s}、部品のライブラリ由来 {len(lib)} 件" if s != "なし" else f"部品のライブラリ由来 {len(lib)} 件だけ", lines, n)
    return r


# ---------------------------------------------------------------- 本体

def main():
    ap = argparse.ArgumentParser(description="新しい版を 1 回で確認して報告を 1 枚にまとめる")
    ap.add_argument("new")
    ap.add_argument("old", nargs="?")
    ap.add_argument("--sim", nargs="*", default=[], help="回路シミュレーションの手順(TOML)。新しい版の回路図で回す")
    ap.add_argument("--runs", type=int, help="シミュレーションのばらつきの回数(手順の値を上書き)")
    ap.add_argument("--out")
    a = ap.parse_args()

    sch, pcb = find_design(a.new)
    osch, opcb = find_design(a.old) if a.old else (None, None)
    for p in (pcb, opcb):   # 読めない基板は、報告を作る前に言って終わる（前は「DRC: 実行できない」の報告になった）
        if p:
            kwork.need_board(p)
    name = (sch or pcb).stem
    out = Path(a.out or f"review_{name}_{datetime.datetime.now():%Y%m%d_%H%M}").resolve()
    out.mkdir(parents=True, exist_ok=True)
    t = kwork.scratch()
    summary, body = [], []

    def step(msg):
        print(f"… {msg}", flush=True)

    if sch:
        step("ERC")
        s, lines, n = erc(sch, t)
        summary.append(("ERC", s, "要確認" if n else "OK"))
        body += ["## ERC", ""] + (lines or ["なし"]) + [""]
    if sch:
        step("回路図の点検")
        items, _ = klint.lint(sch)
        key = lambda t: (t[0], t[2])   # ネット名の変わっただけのものは同じ指摘とみなす(中身=端子と文で比べる)
        old_items = klint.lint(osch)[0] if osch else None
        summary.append(("回路図の点検", f"要確認 {len(items)} 件" + (
            f"(前の版から 解消 {len(set(map(key, old_items)) - set(map(key, items)))}・新規 {len(set(map(key, items)) - set(map(key, old_items)))})"
            if old_items is not None else ""), "要確認" if items else "OK"))
        body += ["## 回路図の点検(設計の定石からの外れ。kicad-plus lint)", ""]
        for cat, where, msg in items:
            new = old_items is not None and (cat, msg) not in {key(t) for t in old_items}
            body.append(f"- [{cat}] **{where}**: {msg}" + (" **(新規)**" if new else ""))
        if old_items:
            gone = [t for t in old_items if key(t) not in {key(u) for u in items}]
            if gone:
                body += ["", "前の版から解消したもの:"] + [f"- ~~[{c}] {w}: {m}~~" for c, w, m in gone]
        body += [""] if items or old_items else ["なし", ""]
    if pcb:
        step("DRC")
        d = drc(pcb, t)
        if d:
            for key, title in (("violations", "DRC"), ("unconnected_items", "未配線"), ("schematic_parity", "回路図との不一致")):
                s, lines, n = d[key]
                summary.append((title, s, "要確認" if n else "OK"))
                body += [f"## {title}", ""] + (lines or ["なし"]) + [""]
        else:   # 前は何も書かず、まとめに DRC の行が無いまま終了コード 0 だった
            summary.append(("DRC", "実行できない", "要確認"))
            body += ["## DRC", "", "基板を読めないか、DRC を実行できない（kicad-plus drc で理由を）", ""]
        ds = re.search(r"\(drillshape (\d+)\)", pcb.read_text(encoding="utf-8"))
        if ds and ds.group(1) != "0":
            summary.append(("出力設定", f"穴の印(drillshape {ds.group(1)})が有効", "要確認"))
            body += ["## 出力設定", "", f"- 穴の印(drillshape {ds.group(1)})が有効。ガーバーの全層に穴の印が入る。メーカー向けは「なし」が基本。", ""]
        step("3D 画像")
        r = run(["kicad-plus", "render", str(pcb), "iso", str(out / "3D_斜め.png")])
        if r.returncode:
            summary.append(("3D 画像", "描けなかった", "要確認"))
        body += ["## 3D", "", "![](3D_斜め.png)" if not r.returncode else r.stdout.strip()[-800:], ""]

    if a.old:
        body += [f"## 前の版との比較", "", f"前の版: `{osch or opcb}`", ""]
        if sch and osch:
            step("部品表・接続の差分")
            na, nb = netlist(osch), netlist(sch)
            rows, n = bom_diff(na, nb)
            summary.append(("部品の変更", f"{n} 個" if rows else "なし", "—"))
            body += ["### 部品表の差分", ""] + (rows or ["なし"]) + [""]
            rows = net_diff(na, nb)
            summary.append(("接続の変更", f"{len(rows)} ネット" if rows else "なし", "—"))
            body += ["### 接続の差分(端子のつながりで比較。ネット名だけの変更は含まない)", ""] + (rows or ["なし"]) + [""]
        if pcb and opcb:
            step("製造データの差分")
            r = run(["kicad-plus", "fabdiff", str(opcb), str(pcb), str(out / "製造データ比較")])
            md = out / "製造データ比較" / "差分まとめ.md"
            # まとめの表から数える（シルク .gto・レジスト .gts なども、片方にしか無い層も入る）
            files = re.findall(r"^\| ([^|]+\.\w+) \| .* \| ([^|]+) \|$", md.read_text(encoding="utf-8"), re.M) if md.exists() else []
            lines = [l for l in r.stdout.splitlines() if l.strip()]
            changed = [n for n, where in files if where != "0"]
            short = [f.replace("board-", "").rsplit(".", 1)[0] for f in changed]
            if r.returncode or not files:
                summary.append(("製造データの差", "比べられなかった", "要確認"))
                lines += [l for l in r.stderr.splitlines() if l.strip()]
            else:
                summary.append(("製造データの差", f"{len(changed)}/{len(files)} ファイル" + (f"({', '.join(short)})" if short else ""), "—"))
            body += ["### 製造データの差(層ごと)", "", "詳細と画像: `製造データ比較/差分まとめ.md`", ""] + [f"    {l}" for l in lines] + [""]
            step("3D の差分")
            for side in ("top", "bottom"):
                png = f"3D差分_{'上面' if side == 'top' else '下面'}.png"
                r = run(["kicad-plus", "renderdiff", str(opcb), str(pcb), side, str(out / png)])
                if r.returncode:
                    summary.append((f"3D の差分({'上面' if side == 'top' else '下面'})", "描けなかった", "要確認"))
                    body += [(r.stderr.strip() or "描けなかった"), ""]
                    continue
                body += [f"{'上面' if side == 'top' else '下面'}: " + " ".join(l for l in r.stdout.splitlines() if "画素" in l), "", f"![]({png})", ""]

    if a.sim:
        body += ["## 回路シミュレーション(新しい版の回路図で)", ""]
        for spec in a.sim:
            spec = Path(spec).resolve()
            step(f"シミュレーション {spec.stem}")
            so = out / f"シミュレーション_{spec.stem}"
            cmd = ["kicad-plus", "sim", "run", str(spec), "--out", str(so)] + (["--sch", str(sch)] if sch else [])
            if a.runs is not None:
                cmd += ["--runs", str(a.runs)]
            r = run(cmd)
            lines = [l for l in r.stdout.splitlines() if l.strip()]
            verdict = next((l for l in lines if l.startswith("判定")), (r.stderr.strip().splitlines() or ["失敗"])[-1])
            stress = next((l.strip() for l in lines if l.strip().startswith("部品の定格:")), "")
            summary.append((f"シミュ {spec.stem}", verdict.split("→")[0].replace("判定:", "").strip() + (f"。{stress}" if stress else ""),
                            "要確認" if "判定: OK" not in verdict else "注意" if re.search(r"注意 [1-9]", stress) else "OK"))
            body += [f"### {spec.stem}", "", f"詳細: `{so.name}/結果.md`", ""] + [f"    {l}" for l in lines[:-1]] + [""]

    md = [f"# 基板の確認: {name}", "",
          f"- 新しい版: `{sch or pcb}`" + (f"(回路図 {datetime.datetime.fromtimestamp(sch.stat().st_mtime):%Y-%m-%d %H:%M} 保存)" if sch else ""),
          f"- 前の版: `{osch or opcb}`" if a.old else "- 前の版: なし",
          f"- 実行: {datetime.datetime.now():%Y-%m-%d %H:%M}(kicad-plus review)", "",
          "## まとめ", "", "| 項目 | 結果 | 判定 |", "|---|---|---|"]
    md += [f"| {k} | {v} | {'**' + j + '**' if j in ('要確認', '注意') else j} |" for k, v, j in summary]
    md += [""] + body
    (out / "報告.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print()
    for k, v, j in summary:
        print(f"  {j:4s} {k}: {v}")
    print(f"→ {out / '報告.md'}")
    return 1 if any(j == "要確認" for _, _, j in summary) else 0


if __name__ == "__main__":
    sys.exit(main())
