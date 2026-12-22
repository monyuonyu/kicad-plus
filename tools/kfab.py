#!/usr/bin/env python3
"""
kfab: 発注前の確認と、基板屋への入稿データ(kicad-plus fab。2026-10-29)

  kicad-plus fab <基板.kicad_pcb> [入稿.zip | -o 入稿.zip] [--name brake] [--paste] [--assembly] [--jlcpcb]
                 [--check-only] [--force] [--json]

  出力は zip ファイル 1 つ(フォルダではない)。既定は基板の隣の <基板名>_入稿.zip。
  -o に .zip で終わらない名前を渡すと .zip を足す。既にあるフォルダを渡すと、その中に <基板名>_入稿.zip
  1. 発注前の確認(どれか引っかかれば zip は作らず終了コード 3。--force で作る)
     - DRC の要確認(違反・未配線・回路図との不一致。kicad-plus drc と同じ数え方。ベタを塗り直して調べる)
     - ベタが古い(塗り直すと DRC の結果が変わる。kicad-plus finish fill <基板> で塗り直す)
     - 基板の上に無い部品(外形の外に仮置きのまま・二重の外形で切り抜きの中)
     - 基板の外形(Edge.Cuts)が無い
  2. ガーバー(銅箔の全層・レジスト・シルク・外形。--paste でペースト。ドリルマークは基板の出力設定にかかわらず
     必ずなし)と、ドリル(Excellon、mm、
     めっき穴とめっき無しの穴を 1 つにまとめる)を書き、要る層がそろっているかを確かめて zip に
  中身は P板.com の入稿の形(ガーバー RS-274X ＋ Excellon のドリル 1 本、mm、ドリルマークなし)。ほかの基板屋も同じ形で受ける
  --name: zip の中のファイル名とガーバーの %TF.ProjectId に使う名前(英字。基板の名前が日本語だと、ファイル名が
          日本語になり ProjectId は「____」に化ける。基板屋のアップローダーや CAM には日本語を嫌うところがある)
  --paste: メタルマスク用にペースト層も入れる（--jlcpcb なら、実装のはんだ印刷に要るので付けなくても入る）
  --check-only: 確認だけ(zip を作らない)
  --assembly: 実装用に、部品表(<名前>_部品表.xlsx・.csv。部品の欄から。kicad-plus bom export と同じ)と
          実装位置(<名前>_実装位置.csv。KiCad の形、mm、両面、実装しない部品は除く)も zip の隣に書く(P板.com などの実装)
  --jlcpcb: JLCPCB の実装の形の部品表(<名前>_BOM_JLCPCB.csv: Comment, Designator, Footprint, LCSC Part #)と
          実装位置(<名前>_CPL_JLCPCB.csv: Designator, Mid X, Mid Y, Layer, Rotation)も zip の隣に書く。
          LCSC の品番は部品の欄(LCSC・LCSC Part など)から。回転は KiCad の角度のまま(JLCPCB の部品の向きと
          ずれることがあるので、発注画面の確認で直す)
  部品表・実装位置は基板の部品から作る(回路図の欄は「回路図から基板を更新」で基板に写る)。
  ガーバーの zip には入れない(基板屋のアップローダーはガーバーとドリルだけを読む。部品表・実装位置は別に上げる)

終了コード(zip ができたかどうかで分ける。0 と 1 のときだけ zip がある):
  0 = zip を作った(確認に引っかかりなし)。--check-only なら、確認に引っかかりなし(zip は作らない)
  1 = zip を作った。ただし確認に引っかかりがある(--force で作ったとき)
  2 = 使い方の誤り(基板が無い・--name の文字など)。zip は作らない
  3 = 確認に引っかかったので zip を作らなかった(--check-only で引っかかりがあったときも 3)
  4 = 書き出しに失敗した(kicad-cli の失敗・要る層が出ない・書けない場所)。zip は作らない
  3・4 で同じ名前の zip が前からあれば消さずに残し、「前に作った物」と標準エラーで知らせる(JSON は old_zip)
"""
import argparse, concurrent.futures, csv, json, os, re, shutil, subprocess, sys, tempfile, zipfile
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
from pathlib import Path

import oserr
import sx

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kinds  # noqa: E402
import kwork  # noqa: E402


def cli():
    paths = os.environ.get("PATH", "").split(os.pathsep)
    return "kicad-cli-plus" if any((Path(p) / "kicad-cli-plus").exists() for p in paths) else "kicad-cli"


def plot_params(text):
    m = re.search(r"\(pcbplotparams(.*?)\n\t\t\)", text, re.S) or re.search(r"\(pcbplotparams(.*?)\)\s*\)", text, re.S)
    return m.group(1) if m else ""


def checks(board, text):
    """発注前の確認 → [{"kind", "message"}]"""
    found = []
    if not re.search(r'\(layers? "?Edge\.Cuts"?\)', text):
        found.append({"kind": "no_outline", "message": "基板の外形(Edge.Cuts)の線が無い(kicad-plus finish outline <基板> で引く)"})
    if not re.search(r"^\s*\((?:pad|segment|arc|via|zone)\s", text, re.M):
        found.append({"kind": "empty", "message": "基板に部品も配線もベタも無い(このまま頼むと、銅の無い板が届く)"})
    r = subprocess.run([sys.executable, str(HERE / "kdrc.py"), str(board), "--stale", "--json"], capture_output=True, text=True)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        found.append({"kind": "drc_failed", "message": "DRC を実行できなかった: " + (r.stderr or r.stdout).strip()[-300:]})
    else:
        stale = d.get("strict", [])
        for s in stale:
            found.append({"kind": "stale_zone_fill", "message": s["description"].split("（", 1)[0]
                          + f"(kicad-plus finish fill {board} で塗り直してから)"})
        d["problems"] = d.get("problems", 0) - len(stale)
        away = [v for v in d.get("violations", []) if v["type"] == "outside_board"]
        if away:
            for cut in (False, True):
                refs = [v["description"].split()[1] for v in away if ("切り抜き" in v["description"]) == cut]
                if refs:
                    found.append({"kind": "outside_board", "message":
                                  ("切り抜き(外形の内側の線)の中にある部品" if cut else "基板の外形の外に残った部品") + f" {len(refs)} 個: "
                                  + "、".join(refs[:12]) + (" …" if len(refs) > 12 else "")
                                  + ("(外形の線が二重になっていないか確かめる。作り直すなら kicad-plus finish outline <基板> --replace)" if cut
                                     else "(kicad-plus route <基板> - で place <部品> x,y か auto)")})
        d["violations"] = [v for v in d.get("violations", []) if v["type"] != "outside_board"]
        d["problems"] -= len(away)
        if d["problems"] > 0:
            count = {}
            for v in d.get("violations", []) + d.get("schematic_parity", []):
                if v["type"] not in d.get("noise_types", []):
                    count[v["type"]] = count.get(v["type"], 0) + 1
            if d.get("unconnected_items"):
                count["未配線"] = len(d["unconnected_items"])
            found.append({"kind": "drc", "message": f"DRC の要確認 {d['problems']} 件: "
                          + "、".join(f"{kinds.heading(k)} {n} 件" for k, n in sorted(count.items())) + "(kicad-plus drc で場所を)"})
    return found


def hints(board, text):
    """発注を止めるほどではないが、知らせておくこと → [{"kind", "message"}]。端子の間を抜くために一部だけ細くするのは普通なので止めない"""
    import kdrc
    tree = kdrc.sx.parse(text, board)
    kdrc.load_net_names(tree)
    narrow, _ = kdrc.narrow_tracks(tree, board.with_suffix(".kicad_pro"))
    if not narrow:
        return []
    narrow.sort(key=lambda n: n["min_mm"] / n["required_mm"])
    return [{"kind": "narrow_track", "message": f"ネットクラスの幅より細い配線のあるネット {len(narrow)} 個: "
             + "、".join(f"{n['net']} {n['min_mm']:g}mm(クラスは {n['required_mm']:g}mm)" for n in narrow[:5])
             + (" …" if len(narrow) > 5 else "") + "(場所は kicad-plus drc --strict、太くするのは kicad-plus finish widen)"}]


EXIT_CLEAN, EXIT_WARN, EXIT_USAGE, EXIT_NOT_MADE, EXIT_FAILED = 0, 1, 2, 3, 4


class MakeError(Exception):
    """書き出しの失敗(終了コード 4)"""


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise MakeError(f"失敗(終了コード {r.returncode}): {' '.join(cmd)}\n{(r.stderr or r.stdout).strip()[-800:]}")
    return r


def part_path(out):
    return out.with_name(out.name + ".part")


def make(board, out, paste=False, name=None):
    text = board.read_text(encoding="utf-8")
    pp = plot_params(text)
    aux = re.search(r"\(useauxorigin\s+(yes|true)\)", pp) is not None
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        # 写しに: ドリルマークは「なし」に(元のファイルは変えない)
        stem = name or board.stem
        work = t / (stem + ".kicad_pcb")
        work.write_text(re.sub(r"\(drillshape\s+\d+\)", "(drillshape 0)", text), encoding="utf-8")
        if board.with_suffix(".kicad_pro").is_file():   # glob だと名前の [ ] を型とみて設定を写し忘れた
            shutil.copy(board.with_suffix(".kicad_pro"), t / (stem + ".kicad_pro"))
        g = t / "gbr"
        g.mkdir()
        # 層は入稿に要るものを決めて出す(基板の出力設定の層の選び方は人によって違い、外形やレジストが抜けていた)
        copper = re.findall(r'\(\d+\s+"((?:F|B|In\d+)\.Cu)"', text.split("(setup", 1)[0])
        layers = copper + ["F.Mask", "B.Mask", "F.SilkS", "B.SilkS", "Edge.Cuts"] + (["F.Paste", "B.Paste"] if paste else [])
        opts = ["--subtract-soldermask"] if re.search(r"\(subtractmaskfromsilk\s+(yes|true)\)", pp) else []
        opts += ["--use-drill-file-origin"] if aux else []
        jobs = [[cli(), "pcb", "export", "gerbers", "--layers", ",".join(layers), *opts, "-o", str(g) + os.sep, str(work)],
                [cli(), "pcb", "export", "drill", "--format", "excellon", "--excellon-units", "mm",
                 "--drill-origin", "plot" if aux else "absolute", "-o", str(g) + os.sep, str(work)]]
        with concurrent.futures.ThreadPoolExecutor() as pool:   # 同時に
            list(pool.map(run, jobs))
        files = sorted(p for p in g.iterdir() if p.is_file() and p.stat().st_size > 0)
        names = [p.name for p in files]
        need = {"表の銅箔": r"(F_Cu|\.gtl$)", "裏の銅箔": r"(B_Cu|\.gbl$)", "外形": r"(Edge_Cuts|\.gm1$)",
                "表のレジスト": r"(F_Mask|\.gts$)", "裏のレジスト": r"(B_Mask|\.gbs$)", "ドリル": r"\.drl$"}
        missing = [k for k, pat in need.items() if not any(re.search(pat, n, re.I) for n in names)]
        if missing:
            raise MakeError(f"入稿に要る層が出ていない: {'・'.join(missing)}(基板の出力設定の層の選び方を確かめる)。"
                             f"出たファイル: {', '.join(names) or 'なし'}")
        drills = [p for p in files if p.suffix.lower() == ".drl"]
        holes = sum(len(re.findall(r"^X[-0-9.]+Y", p.read_text(errors="replace"), re.M)) for p in drills)
        # 仮の名前で書き、実装用の表まで全部できてから本当の名前にする（途中で失敗したとき zip を残さない）
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(part_path(out), "w", zipfile.ZIP_DEFLATED) as z:
            for p in files:
                z.write(p, p.name)
        return {"zip": str(out), "files": [p.name for p in files], "drill_files": [p.name for p in drills], "holes": holes,
                "drill_origin": "plot" if aux else "absolute"}


def kicad_python():
    paths = os.environ.get("PATH", "").split(os.pathsep)
    return "kicad-python" if any((Path(p) / "kicad-python").exists() for p in paths) else sys.executable


def assembly(board, out, name, aux, generic, jlc):
    """実装用の部品表と実装位置を zip の隣に書く → {"files": [...], "notes": [...]}"""
    stem = name or board.stem
    d = out.parent
    files, notes = [], []
    with tempfile.TemporaryDirectory() as t:
        pos = Path(t) / "pos.csv"
        run([cli(), "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both", "--exclude-dnp",
             *(["--use-drill-file-origin"] if aux else []), "-o", str(pos), str(board)])
        rows = list(csv.reader(pos.read_text(encoding="utf-8").splitlines()))
    head, body = rows[0], rows[1:]
    if not body:
        notes.append("実装位置に部品が 1 つも無い(部品の属性「実装位置ファイルから除外」を確かめる)")
    if generic:
        p = d / f"{stem}_実装位置.csv"
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([head] + body)
        files.append(str(p))
        r = subprocess.run([kicad_python(), str(HERE / "kbom.py"), "export", str(board), "-o", str(d / f"{stem}_部品表.xlsx"),
                            "-o", str(d / f"{stem}_部品表.csv"), "--json"], capture_output=True, text=True)
        try:
            bj = json.loads(r.stdout)
        except ValueError:
            raise MakeError(f"部品表を書けなかった: {(r.stderr or r.stdout).strip()[-600:]}")
        files += bj["written"]
        miss = [f"{label} {len(refs)}" for label, refs in bj["missing"].items() if refs]
        if miss:
            notes.append(f"部品表: 欄の無い行 {'・'.join(miss)}(部品の欄に書くと埋まる。一覧は kicad-plus bom export)")
    if jlc:
        idx = {k: i for i, k in enumerate(head)}
        p = d / f"{stem}_CPL_JLCPCB.csv"
        with open(p, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
            for r in body:
                side = r[idx["Side"]].strip().lower()
                w.writerow([r[idx["Ref"]], f"{float(r[idx['PosX']]):.4f}mm", f"{float(r[idx['PosY']]):.4f}mm",
                            "Bottom" if side.startswith("b") else "Top", f"{float(r[idx['Rot']]) % 360:g}"])
        files.append(str(p))
        r = subprocess.run([kicad_python(), str(HERE / "kbom.py"), "export", str(board), "--format", "jlcpcb",
                            "-o", str(d / f"{stem}_BOM_JLCPCB.csv"), "--json"], capture_output=True, text=True)
        try:
            bj = json.loads(r.stdout)
        except ValueError:
            raise MakeError(f"JLCPCB の部品表を書けなかった: {(r.stderr or r.stdout).strip()[-600:]}")
        files += bj["written"]
        if bj["no_lcsc"]:
            notes.append(f"JLCPCB: LCSC の品番が無い部品 {len(bj['no_lcsc'])} 個(" + ", ".join(bj["no_lcsc"][:10])
                         + (" …" if len(bj["no_lcsc"]) > 10 else "") + ")")
    ref = head.index("Ref")
    odd = sorted({r[ref] for r in body} & set(bj["excluded"]))
    if odd:
        notes.append("実装位置にはあるのに部品表から除外の部品: " + ", ".join(odd[:10]) + (" …" if len(odd) > 10 else "")
                     + "(載せるなら回路図で kicad-plus sch set <回路図> <部品> --include-in-bom、載せないなら --dnp。そのあと pcbsync)")
    return {"files": files, "notes": notes, "parts": len(body)}


def output_path(board, opt, name=None):
    """-o の解釈: 省略 → 基板の隣の <基板名か --name>_入稿.zip、既にあるフォルダ(か / で終わる)→ その中、
    .zip で終わらない → .zip を足す。(path, 注記) を返す"""
    default = f"{name or board.stem}_入稿.zip"
    if not opt:
        return board.parent / default, None
    p = Path(opt)
    if p.is_dir() or opt.endswith(("/", os.sep)):
        return p / default, f"-o はフォルダなので、その中に {default} を作る"
    if p.suffix.lower() != ".zip":
        return p.with_name(p.name + ".zip"), f"-o は zip ファイルの名前。.zip を足した: {p.name}.zip"
    return p, None


def main():
    ap = argparse.ArgumentParser(prog="kicad-plus fab", description=__doc__.split("\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("board", metavar="基板.kicad_pcb")
    ap.add_argument("out", nargs="?", metavar="入稿.zip", help="-o と同じ(kicad-plus fab 基板 入稿.zip の形)")
    ap.add_argument("-o", "--output", metavar="入稿.zip",
                    help="書き出す zip ファイル(フォルダではない。既定は基板の隣の <基板名か --name>_入稿.zip)")
    ap.add_argument("--paste", action="store_true", help="ペースト層も入れる(メタルマスク用)")
    ap.add_argument("--name", help="zip の中のファイル名・ProjectId に使う英字の名前")
    ap.add_argument("--check-only", action="store_true", help="確認だけ(zip を作らない)")
    ap.add_argument("--force", action="store_true", help="確認に引っかかっても作る(終了コード 1)")
    ap.add_argument("--assembly", action="store_true", help="実装用の部品表と実装位置も zip の隣に(P板.com などの実装)")
    ap.add_argument("--jlcpcb", action="store_true", help="JLCPCB の形の部品表(BOM)と実装位置(CPL)も zip の隣に")
    ap.add_argument("--json", action="store_true", help="結果を JSON で(written が null なら zip は無い)")
    a = ap.parse_args()
    if a.out and a.output and a.out != a.output:
        ap.error(f"出力が 2 つ: {a.out} と -o {a.output}")
    a.output = a.output or a.out
    board = Path(a.board)
    if not board.is_file() or board.suffix != ".kicad_pcb":
        print(f"基板(.kicad_pcb)がない: {board}", file=sys.stderr)
        return EXIT_USAGE
    if a.name and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", a.name):
        print(f"--name は英数字と _ . - だけ: {a.name}", file=sys.stderr)
        return EXIT_USAGE
    out, out_note = output_path(board, a.output, a.name)
    kwork.need_board(board)  # (壊れていれば、確認を並べる前に終わる)
    text = board.read_text(encoding="utf-8")
    found = checks(board, text)
    hint = hints(board, text)
    result = {"board": str(board), "checks": found, "hints": hint, "written": None, "error": None}
    error = None
    if not a.check_only and (not found or a.force):
        try:
            result["written"] = make(board, out, a.paste or a.jlcpcb, a.name)
            if a.assembly or a.jlcpcb:
                result["assembly"] = assembly(board, out, a.name, result["written"]["drill_origin"] == "plot", a.assembly, a.jlcpcb)
            os.replace(part_path(out), out)
        except (MakeError, OSError) as e:
            error = result["error"] = str(e) if isinstance(e, MakeError) else f"書けない: {e.filename or out}（{oserr.why(e)}）"
            result["written"] = None
            try:
                part_path(out).unlink(missing_ok=True)
            except OSError:
                pass
    if error:
        code = EXIT_FAILED
    elif result["written"]:
        code = EXIT_WARN if found else EXIT_CLEAN
    else:
        code = EXIT_NOT_MADE if found else EXIT_CLEAN
    result["exit_code"] = code
    if code in (EXIT_NOT_MADE, EXIT_FAILED) and out.is_file():   # 前の回の zip を今回の物と取り違えないように
        result["old_zip"] = str(out)
        print(f"注意: {out} は前に作った物（今回の結果ではない）", file=sys.stderr)
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(f"発注前の確認: {'引っかかりなし' if not found else str(len(found)) + ' 件'}")
        for f in found:
            print(f"  ! {f['message']}")
        for h in hint:
            print(f"  参考: {h['message']}")
        w = result["written"]
        if w:
            print(f"中身: {len(w['files'])} ファイル(ドリル {', '.join(w['drill_files'])} に穴 {w['holes']} 個、mm、"
                  f"めっき穴とめっき無しを 1 つに、ドリルマークなし)")
            for n in w["files"]:
                print(f"    {n}")
            if not a.name and not board.stem.isascii():
                print(f"  注意: ファイル名とガーバーの ProjectId が日本語の名前({board.stem})。日本語を嫌う基板屋には --name brake のように英字の名前を")
            if out_note:
                print(f"  注記: {out_note}")
            print(f"→ 入稿の zip: {w['zip']}" + ("(確認の引っかかりを残したまま --force で作った。終了コード 1)" if found else ""))
            asm = result.get("assembly")
            if asm:
                print(f"実装用(zip の隣。実装する部品 {asm['parts']} 個):")
                for f in asm["files"]:
                    print(f"  → {f}")
                for n in asm["notes"]:
                    print(f"  注意: {n}")
        elif error:
            print(f"入稿データを書き出せなかった(終了コード 4): {error}", file=sys.stderr)
        elif found and not a.check_only:
            print("入稿データは作らなかった(終了コード 3。直してからもう一度。このまま作るなら --force)")
    return code


if __name__ == "__main__":
    sys.exit(main())
