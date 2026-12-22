#!/usr/bin/env python3
"""
krender: kicad-plus render / step の中身(2026-10-20)

  kicad-plus render <基板> [視点,視点,...] [出力.png] [--placeholder-boxes] [--height 5] [-w 1600 -h 1200] [--zoom 0.8]
      視点は top / bottom / left / right / front / back / iso / iso-hq。カンマで並べると 1 回で全部描き、
      出力は <出力の名前>_<視点>.png(出力を省くと <基板名>_<視点>.png)。視点ごとの時間を表示
  kicad-plus step <基板> [出力.step | -o 出力.step] [--placeholder-boxes] [--height 5] [--strict] [--no-vrml-subst] [kicad-cli pcb export step の引数 ...]
      VRML（.wrl）のモデルは STEP に入らない（KiCad の STEP の書き出しは VRML を使えない）ので、既定で
      同じ名前の .step/.stp（同じフォルダ → KICADn_3DMODEL_DIR・KISYS3DMOD・本家の 3dmodels の同じ道筋）に差し替え、
      無ければ箱（外形は VRML の座標、高さは欄 Height → VRML の座標）にする。終わりに部品ごとの一覧
      （差し替え・箱・胴体の無い部品・抜けた部品と理由）。
      終了コード: 0 = STEP を書いた（一覧は注意として）、1 = 書いたが --strict で胴体の抜けた部品がある、
                  2 = 使い方の誤り、4 = 書けなかった

どちらも先に 3D モデルの無いフットプリントを一覧にする(STEP・画像では胴体が抜けるため)。
基板の隣に割り当て表(3dmodels.toml。--models-map で別の物)があれば、そのメーカーの STEP を先に使う。
--placeholder-boxes で、無いモデルを F.Fab / F.CrtYd の外形の箱に置き換えた基板の写しから作る(元の基板は変えない)。
"""
import argparse, os, re, shutil, subprocess, sys, tempfile, time
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
from pathlib import Path

import oserr

HERE = Path(__file__).resolve().parent
VIEWS = {"top": ["--side", "top"], "bottom": ["--side", "bottom"], "left": ["--side", "left"],
         "right": ["--side", "right"], "front": ["--side", "front"], "back": ["--side", "back"],
         "iso": ["--rotate", "-45,0,45", "--perspective"],
         "iso-hq": ["--rotate", "-45,0,45", "--perspective", "--quality", "high", "--floor"]}
ISO_ZOOM = 0.8   # 遠近をつけると手前の角が大きく写り、等倍では画面の下で切れる


def prepare(pcb, boxes, height, tmp, models_map=None, step=False):
    """3D モデルを点検し、割り当て表（3dmodels.toml）があればそのモデルを、--placeholder-boxes なら残りに箱を
    入れた写しを作って、その道筋を返す（元の基板は変えない）。step なら VRML（.wrl）を STEP に差し替えるか箱にする
    （KiCad の STEP の書き出しは VRML を使えず、黙って抜けた）。→ (道筋, 写しを作った結果の JSON か None)"""
    mp = ["--map", models_map] if models_map else []
    r = subprocess.run(["kicad-python", str(HERE / "k3d.py"), "check", pcb, *mp], stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE if step else None, text=True)
    if r.returncode == 2:   # 基板・割り当て表を読めない: step でも理由を出す
        sys.stderr.write(r.stderr or "")
        sys.exit(2)
    has_map = bool(models_map) or (Path(pcb).resolve().parent / "3dmodels.toml").is_file()
    if not boxes and not has_map and not step:
        return pcb, None
    out = Path(tmp) / Path(pcb).name
    pro = Path(pcb).with_suffix(".kicad_pro")
    if pro.exists():
        shutil.copy(pro, out.with_suffix(".kicad_pro"))
    r = subprocess.run(["kicad-python", str(HERE / "k3d.py"), "prepare", pcb, str(out), "--height", str(height), *mp]
                       + (["--boxes"] if boxes else []) + (["--step", "--json"] if step else []),
                       stdout=subprocess.PIPE if step else None, text=True)
    if r.returncode != 0 or not out.exists():
        print("3D モデルを入れた写しを作れなかった", file=sys.stderr)
        sys.exit(4 if step else 1)
    if step:
        import json
        return str(out), json.loads(r.stdout)
    return str(out), None


def step_parts(pcb, models_map):
    """部品ごとの 3D モデルの状態（k3d check --all --json）"""
    import json
    mp = ["--map", models_map] if models_map else []
    r = subprocess.run(["kicad-python", str(HERE / "k3d.py"), "check", pcb, "--all", "--json", *mp], capture_output=True, text=True)
    try:
        return json.loads(r.stdout)["components"]
    except (ValueError, KeyError):
        return []


def step_summary(pcb, prep, log, models_map, boxes, strict):
    """STEP に何が入って何が抜けたかを部品ごとに。→ 胴体の無いまま残った部品の一覧"""
    left = set(re.findall(r"Could not add 3D model for (\S+?)\.?$", log, re.M))
    comps = step_parts(pcb, models_map)
    sub = {x["ref"]: x for x in prep.get("vrml_substituted", [])}
    vbox = {x["ref"]: x for x in prep.get("vrml_boxes", [])}
    box = {x["ref"]: x for x in prep.get("boxes", [])}
    skip = {x["ref"]: x for x in prep.get("no_body_skipped", [])}
    missing = []
    for c in comps:
        ref = c["ref"]
        if ref in sub or ref in vbox or ref in box or ref in skip or c["status"] in ("skip", "hidden"):
            continue
        if ref in left or c["label"] in ("見つからない", "なし"):
            missing.append((ref, c["detail"] if ref not in left else "KiCad がモデルを読めなかった（" + c["detail"] + "）"))
    for ref in sorted(left - {c["ref"] for c in comps}):
        missing.append((ref, "KiCad がモデルを読めなかった"))
    n = len(comps)
    print(f"STEP の部品: {n} 個のうち、VRML の代わりの STEP {len(sub)}・VRML だけなので箱 {len(vbox)}・"
          f"モデルが無いので箱 {len(box)}・胴体の無い部品 {len(skip)}・胴体の抜けた部品 {len(missing)}")
    for x in sub.values():
        print(f"  VRML の代わりに STEP: {x['ref']:8s} {x['to']}（{x['where']}）")
    for x in vbox.values():
        print(f"  VRML だけ（同じ名前の STEP が無い）なので箱: {x['ref']:8s} {x['size'][0]}×{x['size'][1]}×{x['height']} mm"
              f"（外形は {x['from']}、高さは {x['height_from']}。{x['vrml']}）")
    for x in box.values():
        print(f"  モデルが無いので箱: {x['ref']:8s} {x['size'][0]}×{x['size'][1]}×{x['height']} mm（{x['from']} の外形、高さは {x['height_from']}）")
    if skip:
        print("  箱にしない（胴体の無い部品）: " + "、".join(f"{x['ref']} {x['label']}" for x in skip.values()))
    for ref, why in missing:
        print(f"  胴体が抜けた: {ref:8s} {why}")
    if missing and not boxes:
        print("  （--placeholder-boxes で外形の箱にできる）")
    return missing


def run_step(a, rest, src, prep, stem):
    out = a.out or stem + ".step"
    with tempfile.TemporaryDirectory() as t2:
        tmp_out = Path(t2) / Path(out).name
        r = subprocess.run(["kicad-cli-plus", "pcb", "export", "step", *rest, "-o", str(tmp_out), src],
                           capture_output=True, text=True)
        log = (r.stdout + r.stderr).strip()
        written = tmp_out.is_file() and tmp_out.stat().st_size > 0
        if written:
            try:
                Path(out).resolve().parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(tmp_out), os.path.abspath(out))
            except OSError as e:
                print(f"失敗: STEP を書けなかった: {out}（{oserr.why(e)}）", file=sys.stderr)
                return 4
    # kicad-cli は、モデルが 1 つでも読めないと STEP を書いたうえで終了コード 2 を返す（試用のレポート）。
    # 書けたかどうかはファイルで見て、読めなかったモデルは部品ごとの一覧に出す
    # 書けたときは、誤り・警告の行だけ（8.0.9 の kicad-cli は途中の経過も全部出す。翻訳されると日本語）
    for l in log.splitlines():
        if re.search(r"error|warning|エラー|警告", l, re.I) and not l.startswith(("Could not add 3D model", "File not found")):
            print(l)
    if not written:
        print(log[-1500:])
        print(f"失敗: STEP を書けなかった(kicad-cli の終了コード {r.returncode})")
        return 4
    missing = step_summary(a.pcb, prep or {}, log, a.models_map, a.placeholder_boxes, a.strict)
    print(f"→ {out}")
    return 1 if a.strict and missing else 0


def main():
    cmd = sys.argv[1]
    ap = argparse.ArgumentParser(prog=f"kicad-plus {cmd}", add_help=True, conflict_handler="resolve")
    ap.add_argument("pcb")
    ap.add_argument("--placeholder-boxes", action="store_true", help="無い 3D モデルを外形の箱で代用")
    ap.add_argument("--height", type=float, default=5.0, help="箱の高さ mm(部品の欄 Height が無いとき。既定 5)")
    ap.add_argument("--models-map", help="3D モデルの割り当て表(既定は基板の隣の 3dmodels.toml)")
    if cmd == "render":
        ap.add_argument("views", nargs="?", default="iso")
        ap.add_argument("out", nargs="?")
        ap.add_argument("-w", "--width", default="1600")
        ap.add_argument("-h", "--height-px", default="1200")
        ap.add_argument("--zoom", type=float, metavar="倍", help=f"大きさ（1 で KiCad の既定。省くと iso は {ISO_ZOOM:g}、ほかは 1）")
        a = ap.parse_args(sys.argv[2:])
    else:
        ap.add_argument("out", nargs="?")
        ap.add_argument("-o", "--output", metavar="出力.step", help="出力.step と同じ")
        ap.add_argument("--no-vrml-subst", action="store_true",
                        help="VRML(.wrl)のモデルを STEP に差し替えず、箱にもしない(KiCad のまま。VRML の部品は抜ける)")
        ap.add_argument("--strict", action="store_true", help="胴体の抜けた部品が残ったら終了コード 1")
        a, rest = ap.parse_known_args(sys.argv[2:])
        if a.out and a.out.startswith("-"):
            rest.insert(0, a.out); a.out = None
        if a.out and a.output and a.out != a.output:
            ap.error(f"出力が 2 つ: {a.out} と -o {a.output}")
        a.out = a.output or a.out   # 前は -o を kicad-cli に渡していて「Duplicate argument -o」で失敗した
    if getattr(a, "zoom", None) is not None and not a.zoom > 0:
        ap.error(f"--zoom は正の数（{a.zoom:g}）")
    if not Path(a.pcb).is_file():
        print(f"基板がない: {a.pcb}", file=sys.stderr)
        return 2
    stem = a.pcb[:-len(".kicad_pcb")] if a.pcb.endswith(".kicad_pcb") else a.pcb
    with tempfile.TemporaryDirectory() as tmp:
        step = cmd == "step" and not getattr(a, "no_vrml_subst", False)
        src, prep = prepare(a.pcb, a.placeholder_boxes, a.height, tmp, a.models_map, step=step)
        if cmd == "step":
            return run_step(a, rest, src, prep, stem)
        views = [v.strip() for v in a.views.split(",") if v.strip()]
        bad = [v for v in views if v not in VIEWS]
        if bad:
            print(f"視点 {', '.join(bad)} は無い。使えるのは {' / '.join(VIEWS)}(カンマで並べると複数)", file=sys.stderr)
            return 2
        if len(views) == 1:
            outs = [a.out or f"{stem}_{views[0]}.png"]
        else:
            base = a.out[:-4] if a.out and a.out.lower().endswith(".png") else (a.out or stem)
            outs = [f"{base}_{v}.png" for v in views]
        for out in outs:   # 書けない場所は、描く前にそう言う
            d = Path(out).resolve().parent
            try:
                d.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                print(f"失敗: 画像を書けない: {out}（{oserr.why(e)}）", file=sys.stderr)
                return 4
            if not os.access(d, os.W_OK) or Path(out).is_dir():
                print(f"失敗: 画像を書けない: {out}（{'同じ名前のフォルダがある' if Path(out).is_dir() else '書き込みの権限が無い'}）", file=sys.stderr)
                return 4
        rc, total = 0, time.time()
        for v, out in zip(views, outs):
            t = time.time()
            zoom = a.zoom or (ISO_ZOOM if v.startswith("iso") else 1)
            r = subprocess.run(["kicad-cli-plus", "pcb", "render", *VIEWS[v], "--zoom", f"{zoom:g}", "-w", a.width, "-h", a.height_px,
                                "-o", os.path.abspath(out), src], capture_output=True, text=True)
            ok = r.returncode == 0 and Path(out).exists()
            print(f"→ {out}  ({v}、{time.time() - t:.1f} 秒)" if ok else f"× {v}: 失敗\n{(r.stdout + r.stderr)[-800:]}")
            rc |= 0 if ok else 1
        if len(views) > 1:
            print(f"合計 {time.time() - total:.1f} 秒({len(views)} 枚)")
        return rc


if __name__ == "__main__":
    sys.exit(main())
