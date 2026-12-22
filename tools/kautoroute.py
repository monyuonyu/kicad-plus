#!/usr/bin/env python3
"""kicad-plus autoroute: 基板全体を Freerouting で自動配線する（画面なし。pcbnew を使う。kicad-python で動かす）

使い方:
  kicad-plus autoroute <入力.kicad_pcb> [出力.kicad_pcb] [--passes 20] [--timeout 600] [--threads N]
                        [--rip-up] [--jar freerouting.jar] [--json]

出力を省くか入力と同じ名前にすると入力を上書きし、前の版を <基板のフォルダ>/.kicad-plus/backup/ に控える
（kicad-plus undo で戻す）。そのときは Freerouting の DSN・SES・ログも .kicad-plus/autoroute/ に置く。

流れ: 元の基板の未配線を数える → DSN に書き出す → Freerouting（画面なし）→ SES を取り込む →
      ベタを塗り直す → 片端がどこにもつながらない配線の切れ端を消す → 出力に保存（入力は変えない）→ 出力を DRC にかけ、未配線と新しく増えた違反を出す。

  基板の外に残った部品（未配置。外形のある基板で、部品の中心が外形の外）があれば配線せずに一覧を出して終了コード 1
  （--allow-unplaced で構わず配線する）
  --rip-up   既存の配線とビアを剥がしてから配線し直す（既定は、今ある配線を残して足りない所だけ）
  --keep-stubs  切れ端を消さない（既定は消す。Freerouting はパッドの手前で止まった短い配線を残すことがある）
  --jar      Freerouting の jar（既定: 環境変数 FREEROUTING_JAR → 配布版に同梱の <build>/freerouting/freerouting.jar
             → ~/.local/share/kicad-ja-plus/freerouting.jar ほか）
             入手先: https://github.com/freerouting/freerouting/releases （Java 25 以降が要る）
             java は 環境変数 FREEROUTING_JAVA → jar の隣の jre/ → 同梱の <build>/freerouting/jre → JAVA_HOME → PATH の順に探す

終了コード: 0 = 未配線なし・新しい違反なし、1 = 残った、2 = 使い方の誤り・実行できない
"""
import argparse
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import collections
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitrans  # noqa: E402
import kwork  # noqa: E402

JARS = ["~/.local/share/kicad-ja-plus/freerouting.jar", "~/.local/share/freerouting/freerouting.jar",
        "~/cad-mcp-lab/tools/freerouting/freerouting-2.4.1.jar"]
NOISE = ("lib_footprint_mismatch", "lib_footprint_issues", "silk_edge_clearance", "silk_overlap", "silk_over_copper")


def bundled_dirs():
    """配布版に同梱した Freerouting の置き場（<build>/freerouting。入口が KICAD_LOCAL_BUILD を設定する）"""
    dirs = []
    for env in ("KICAD_LOCAL_BUILD", "KICAD_LOCAL_HOME"):
        if os.environ.get(env):
            dirs.append(Path(os.environ[env]) / "freerouting")
    dirs.append(Path(__file__).resolve().parent.parent / "build" / "freerouting")
    return dirs


def find_jar(arg):
    for c in [arg, os.environ.get("FREEROUTING_JAR")] + [str(d / "freerouting.jar") for d in bundled_dirs()] + JARS:
        if c and Path(c).expanduser().is_file():
            return Path(c).expanduser()
    return None


def find_java(jar):
    exe = "java.exe" if os.name == "nt" else "java"
    cands = [os.environ.get("FREEROUTING_JAVA"), str(jar.parent / "jre" / "bin" / exe)]
    cands += [str(d / "jre" / "bin" / exe) for d in bundled_dirs()]
    if os.environ.get("JAVA_HOME"):
        cands.append(str(Path(os.environ["JAVA_HOME"]) / "bin" / exe))
    for c in cands:
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return c
    return shutil.which("java")


def drc(path):
    out = kwork.scratch() / "drc.json"
    subprocess.run(["kicad-cli-plus", "pcb", "drc", "--format", "json", "-o", str(out), str(path)],
                   capture_output=True, text=True)
    return json.loads(out.read_text(encoding="utf-8")) if out.exists() else None


def types(d):
    return collections.Counter(v["type"] for v in d.get("violations", []) if v["type"] not in NOISE)


def in_zone(board, via):
    """同じネットのベタの中のビア（つなぎ・放熱のビア）は、片面だけでも残す"""
    for z in board.Zones():
        if z.GetNetCode() != via.GetNetCode():
            continue
        for layer in z.GetLayerSet().Seq():
            if via.IsOnLayer(layer) and z.HitTestFilledArea(layer, via.GetPosition()):
                return True
    return False


def remove_stubs(board, rounds=20):
    """片端がつながらない配線（切れ端）と、1 つの層にしかつながらないビアを消す。消すと次の切れ端が出るので、出なくなるまで繰り返す。
    つながりの判定は KiCad の TestTrackEndpointDangling（パッド・ビア・ほかの配線・ベタ）。
    返り値: [{"net", "layer", "length_mm", "x", "y"}]"""
    removed = []
    for _ in range(rounds):
        board.BuildConnectivity()
        con = board.GetConnectivity()
        dead = [t for t in board.GetTracks() if con.TestTrackEndpointDangling(t, False)
                and not (isinstance(t, pcbnew.PCB_VIA) and in_zone(board, t))]
        if not dead:
            break
        for t in dead:
            via = isinstance(t, pcbnew.PCB_VIA)
            p = t.GetPosition() if via else t.GetStart()
            removed.append({"net": t.GetNetname(), "layer": "via" if via else t.GetLayerName(),
                            "length_mm": 0 if via else round(pcbnew.ToMM(t.GetLength()), 3),
                            "x": round(pcbnew.ToMM(p.x), 3), "y": round(pcbnew.ToMM(p.y), 3)})
            board.Remove(t)
    return removed


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("input")
    ap.add_argument("output", nargs="?", help="省くか入力と同じなら上書き（前の版は .kicad-plus/backup/ に）")
    ap.add_argument("-o", dest="output_too", metavar="出力", help="出力。input の次に書くのと同じ")
    ap.add_argument("--passes", type=int, default=20)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--threads", type=int)
    ap.add_argument("--rip-up", action="store_true")
    ap.add_argument("--keep-stubs", action="store_true")
    ap.add_argument("--jar")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--allow-unplaced", action="store_true", help="基板の外に部品が残っていても配線する")
    a = ap.parse_args()
    a.output = a.output or a.output_too
    inplace = kwork.in_place(a.input, a.output)
    src = Path(a.input)
    dst = src if inplace else Path(a.output)
    if not src.is_file():
        sys.stderr.write(f"基板がない: {src}\n")
        return 2
    board = kwork.open_board(str(src))
    # 基板の外に残った部品（未配置）があるまま配線しない（現場で 7 個に気づかず自動配線へ進んだ）
    try:
        un = kwork.unplaced(board)
    except Exception as e:   # この版の pcbnew で確かめられなくても配線は止めない（そう言う）
        sys.stderr.write(f"注意: 未配置の部品の確認ができなかった（{type(e).__name__}: {e}）。確かめずに進む\n")
        un = []
    if un and not a.allow_unplaced:
        sys.stderr.write(f"未配置の部品が {len(un)} 個ある（基板の外）。先に置く（kicad-plus route <基板> - で place <部品> auto）:\n"
                         + "".join(f"    {r}  ({x}, {y})\n" for r, x, y in un)
                         + "このまま配線するなら --allow-unplaced\n")
        if a.json:
            print(json.dumps({"ok": False, "unplaced": [r for r, _, _ in un]}, ensure_ascii=False))
        return 1
    if not any(p.GetNetCode() > 0 for f in board.GetFootprints() for p in f.Pads()):
        sys.stderr.write("配線する物が無い: ネットの付いた部品が基板に 1 つも無い（先に kicad-plus pcbsync --in-place で回路図を反映する）\n")
        return 2
    if a.jar and not Path(a.jar).expanduser().is_file():   # 黙って別の jar で配線しない
        sys.stderr.write(f"--jar の jar が無い: {a.jar}\n")
        return 2
    jar = find_jar(a.jar)
    if jar is None:
        sys.stderr.write("Freerouting の jar が見つからない。--jar か FREEROUTING_JAR で指定する\n"
                         "入手先: https://github.com/freerouting/freerouting/releases\n")
        return 2
    java = find_java(jar)
    if not java:
        sys.stderr.write("java が無い（Freerouting 2.4.1 には Java 25 以降が要る。FREEROUTING_JAVA で指定できる）\n")
        return 2

    before = drc(src)
    if before is None:
        sys.stderr.write(f"DRC を実行できない: {src}\n")
        return 2
    if inplace:
        work = kwork.work_dir(src) / "autoroute"
        work.mkdir(exist_ok=True)
    else:
        work = Path(tempfile.mkdtemp(prefix="kautoroute_"))
    ripped = 0
    if a.rip_up:
        for t in list(board.GetTracks()):
            board.Remove(t)
            ripped += 1
    dsn, ses = work / "board.dsn", work / "board.ses"
    for old in (dsn, ses):   # 作業用フォルダは前の回の物が残っている。前の SES を取り込まないように
        if old.exists():
            old.unlink()
    if not pcbnew.ExportSpecctraDSN(board, str(dsn)):
        sys.stderr.write("DSN に書き出せない\n")
        return 2

    cmd = [java, "-Djava.awt.headless=true", "-jar", str(jar), "-de", str(dsn), "-do", str(ses), "-mp", str(a.passes),
           "--gui.enabled=false"]
    if a.threads:
        cmd += ["-mt", str(a.threads)]
    log = work / "freerouting.log"
    try:
        with open(log, "w") as f:
            r = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=a.timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
    if not ses.exists():
        sys.stderr.write(f"Freerouting が結果を出さなかった（{'時間切れ' if timed_out else '失敗'}）。ログ: {log}\n")
        return 2

    # SES は配線とビアをすべて置き換えるので、取り込む前に剥がす
    for t in list(board.GetTracks()):
        board.Remove(t)
    if not pcbnew.ImportSpecctraSES(board, str(ses)):
        sys.stderr.write(f"SES を取り込めない: {ses}\n")
        return 2
    board.BuildListOfNets()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    stubs = [] if a.keep_stubs else remove_stubs(board)
    if stubs:
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    saved = kwork.backup(src, "autoroute") if inplace else None
    kwork.write_board(str(dst), board)
    pro = src.with_suffix(".kicad_pro")
    if pro.exists() and not dst.with_suffix(".kicad_pro").exists():
        shutil.copy(pro, dst.with_suffix(".kicad_pro"))

    after = drc(dst)
    if after is None:
        sys.stderr.write(f"基板は書いた（{dst}）が、DRC を実行できないので結果を確かめられない\n")
        return 2
    new_types = types(after) - types(before)
    tracks = sum(1 for t in board.GetTracks() if not isinstance(t, pcbnew.PCB_VIA))
    vias = sum(1 for t in board.GetTracks() if isinstance(t, pcbnew.PCB_VIA))
    res = {"input": str(src), "output": str(dst), "jar": str(jar), "java": java, "unconnected_before": len(before.get("unconnected_items", [])),
           "unconnected_after": len(after.get("unconnected_items", [])), "tracks": tracks, "vias": vias,
           "ripped": ripped, "stubs_removed": stubs, "backup": str(saved) if saved else None, "new_violations": dict(new_types), "timed_out": timed_out, "log": str(log),
           "unconnected": [" ⇔ ".join(i.get("description", "") for i in v.get("items", [])[:2])
                           for v in after.get("unconnected_items", [])]}
    res["ok"] = res["unconnected_after"] == 0 and not new_types
    if res["ok"] and not inplace:   # 全部つながった: /tmp に作業用フォルダを残さない(だめだった時はログを見る)
        shutil.rmtree(work, ignore_errors=True)
        res["log"] = log = None
    if a.json:
        json.dump(res, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        print(f"未配線 {res['unconnected_before']} → {res['unconnected_after']}、配線 {tracks} 本・ビア {vias} 個"
              + (f"（剥がした {ripped}）" if ripped else "") + (f"、時間切れ（{a.timeout} 秒）" if timed_out else ""))
        if stubs:
            print(f"  切れ端を消した: {len(stubs)} 本（" + "、".join(f"{x['net'] or '-'} {x['length_mm']}mm"
                                                           for x in stubs[:6]) + ("…" if len(stubs) > 6 else "") + "）")
        for u in res["unconnected"][:10]:
            print(f"  残った: {kitrans.japanese(u) if isinstance(u, str) else u}")
        for t, n in new_types.items():
            print(f"  ! 新しく増えた違反: {t} {n} 件")
        print(f"→ {dst}" + (f"（Freerouting のログ: {log}）" if log else "") + kwork.note(dst, saved))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
