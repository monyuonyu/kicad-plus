#!/usr/bin/env python3
"""kicad-plus new: 新しい設計（プロジェクト・回路図・基板）を画面なしで作る

  kicad-plus new <名前 か フォルダ/名前> [--width 60 --height 45] [--origin 100,100] [--round 1] [--layers 2]
                 [--title 表題] [--json]

  <名前>.kicad_pro・<名前>.kicad_sch・<名前>.kicad_pcb を作る（形式は土台の KiCad の版のもの）。同じ名前の
  ファイルが 1 つでもあれば、何も書かずに止まる。
  --width・--height を渡すと、その大きさ（mm）の外形（Edge.Cuts）も描く。--origin は左上の角（既定 100,100）
  --layers は銅の層の数（2・4・6 …）

このあと:
  kicad-plus sch <回路図> 手順.txt             部品を置いて、端子にネットを付ける（add R1 10k Device:R at 100,80 1=VCC 2=OUT …）
  kicad-plus erc <回路図>
  kicad-plus pcbsync --in-place <基板>         回路図を基板へ（部品は基板の外に仮置き）
  kicad-plus route <基板> -                    place <部品> x,y か place <部品> auto

終了コード: 0 = 作った、2 = 使い方の誤り・もうある、4 = 書けない
"""
import argparse
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import json
import os
import sys
import uuid
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kfinish  # noqa: E402
import kwork  # noqa: E402


def schematic(title):
    """空の回路図。形式の版は基板の版から（KiCad 8 = 20231120、10 はそれより新しい版でも読める 20250114）"""
    v = 20231120 if int(pcbnew.GetMajorMinorVersion().split(".")[0]) < 9 else 20250114
    q = json.dumps(title, ensure_ascii=False)
    return (f'(kicad_sch\n\t(version {v})\n\t(generator "eeschema")\n\t(generator_version "{pcbnew.GetMajorMinorVersion()}")\n'
            f'\t(uuid "{uuid.uuid4()}")\n\t(paper "A4")\n' + (f"\t(title_block\n\t\t(title {q})\n\t)\n" if title else "")
            + '\t(lib_symbols)\n\t(sheet_instances\n\t\t(path "/"\n\t\t\t(page "1")\n\t\t)\n\t)\n)\n')


def main():
    ap = argparse.ArgumentParser(prog="kicad-plus new", description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("name", metavar="名前")
    ap.add_argument("--width", type=float)
    ap.add_argument("--height", type=float)
    ap.add_argument("--origin", default="100,100", metavar="x,y")
    ap.add_argument("--round", type=float, default=1.0)
    ap.add_argument("--layers", type=int, default=2)
    ap.add_argument("--title", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    base = Path(a.name)
    if base.suffix in (".kicad_pcb", ".kicad_sch", ".kicad_pro"):
        base = base.with_suffix("")
    if a.name.endswith(("/", os.sep)) or base.is_dir():   # フォルダなら、その中にフォルダと同じ名前で
        base = base / base.resolve().name
    files = {k: base.with_name(base.name + "." + k) for k in ("kicad_pro", "kicad_sch", "kicad_pcb")}
    if bool(a.width) != bool(a.height):
        ap.error("--width と --height は両方いる")
    if a.width is not None and not (0 < a.width <= 1000 and 0 < a.height <= 1000):
        ap.error("--width・--height は 0 より大きく 1000 mm まで")
    if a.round < 0:
        ap.error(f"--round は 0 以上（{a.round:g}）")
    if a.layers not in range(2, 33, 2):
        ap.error(f"--layers は 2〜32 の偶数（{a.layers}）")
    try:
        x, y = (float(v) for v in a.origin.split(","))
    except ValueError:
        ap.error(f"--origin は x,y（mm）: {a.origin}")
    there = [str(p) for p in files.values() if p.exists()]
    if there:
        sys.stderr.write("もうあるので何も書かなかった: " + "、".join(there) + "\n")
        return 2
    try:
        base.parent.mkdir(parents=True, exist_ok=True)
        board = pcbnew.NewBoard(str(files["kicad_pcb"].resolve()))
        board.SetCopperLayerCount(a.layers)
        if a.title:
            board.GetTitleBlock().SetTitle(a.title)
        if a.width:
            r = kfinish.cmd_outline(board, argparse.Namespace(width=a.width, height=a.height, origin=(x, y), round=a.round,
                                                              replace=False, margin=0))
            if not r["ok"]:
                sys.stderr.write(r["error"] + "\n")
                for p in files.values():
                    p.unlink(missing_ok=True)
                return 2
        kwork.write_board(files["kicad_pcb"], board)
        files["kicad_sch"].write_text(schematic(a.title), encoding="utf-8")
        if not files["kicad_pro"].exists():
            files["kicad_pro"].write_text(json.dumps({"meta": {"filename": files["kicad_pro"].name, "version": 1}}) + "\n", encoding="utf-8")
    except OSError as e:
        sys.stderr.write(f"書けない: {e.filename or base}（{e.strerror or e}）\n")
        return 4
    out = [str(p) for p in files.values()]
    if a.json:
        print(json.dumps({"written": out, "size_mm": [a.width, a.height] if a.width else None, "layers": a.layers}, ensure_ascii=False, indent=1))
    else:
        for p in out:
            print(f"→ {p}")
        print("次: kicad-plus sch で部品を置く → erc → pcbsync --in-place で基板へ（kicad-plus new --help に続き）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
