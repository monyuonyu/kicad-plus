#!/usr/bin/env python3
"""kicad-plus view: 基板の 2D の図を、注釈つきで画像にする（画面なし。pcbnew を使う。kicad-python で動かす）

使い方:
  kicad-plus view <基板.kicad_pcb> [-o 出力.png] [--net 名前 ...] [--drc] [--ref] [--layers F.Cu,B.Cu]
                   [--region x0,y0,x1,y1] [--size 1600] [--json]

  --net      そのネットを明るく太く描き、ほかを薄くする（何度でも。* ? のワイルドカード可）
  --drc      DRC の違反と基板の外にある部品に番号つきの赤い丸を付け、未配線の組をオレンジの線で結ぶ。
             番号と内容の一覧も出す
  --ref      部品番号を描く
  --layers   描く銅の層（既定はすべて）
  --region   この範囲（mm）だけを拡大して描く
  --json     画像のほかに、描いたもの（ネット・違反の番号と位置）を JSON で出す

終了コード: 0 描いた／1 描いたが、--net に当たるネットが無い／2 読めない・範囲や層が違う／4 書けない

AI や人が「見て」確かめるためのもの。色: 表の銅=赤、裏=青、内層=緑系、パッド=金、ビア=灰、ベタは薄く。
"""
import argparse
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import kinds
import kitrans
import oserr

import pcbnew
from kwork import outside
from PIL import Image, ImageDraw, ImageFont

LAYER_COLORS = {"F.Cu": (200, 52, 52), "B.Cu": (52, 92, 200)}
INNER = [(40, 150, 90), (150, 120, 40), (120, 60, 160), (40, 140, 150)]
PAD = (210, 170, 40)
VIA = (130, 130, 130)
EDGE = (40, 40, 40)
HIGHLIGHT = (20, 200, 60)
MARK = (230, 20, 20)
RATS = (255, 140, 0)


def font(size):
    for f in ("/usr/share/fonts/opentype/ipaexfont-gothic/ipaexg.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def mm(v):
    return pcbnew.ToMM(v)


def run_drc(path):
    """DRC の結果。動かなければ理由を出して終了コード 2（違反が無いように見える画像を作らない）"""
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "drc.json"
        r = subprocess.run(["kicad-cli-plus", "pcb", "drc", "--format", "json", "-o", str(out), str(path)],
                           capture_output=True, text=True)
        if not out.exists():
            sys.stderr.write(f"DRC を実行できない: {path}\n{oserr.cli(r.stdout + r.stderr)}\n")
            sys.exit(2)
        return json.loads(out.read_text(encoding="utf-8"))


def parse_region(text):
    """「x0,y0,x1,y1」（mm）→ 左上・右下の順の 4 つの数。形が違えば None"""
    try:
        x0, y0, x1, y1 = (float(v) for v in text.split(","))
    except ValueError:
        return None
    x0, y0, x1, y1 = min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)
    return (x0, y0, x1, y1) if x1 - x0 > 0 and y1 - y0 > 0 else None


class Canvas:
    def __init__(self, x0, y0, x1, y1, size):
        self.x0, self.y0 = x0, y0
        self.scale = size / max(x1 - x0, y1 - y0)
        self.w, self.h = int((x1 - x0) * self.scale) + 1, int((y1 - y0) * self.scale) + 1
        self.img = Image.new("RGB", (self.w, self.h), (250, 250, 247))
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def p(self, x, y):
        """mm → 画素"""
        return ((x - self.x0) * self.scale, (y - self.y0) * self.scale)

    def outline(self, chain):
        """多角形の頂点を画素で。描く時間は辺の数 × 高さなので、前の点から 1/8 画素も動かない点は省く
        （塗ったベタの丸い角は、見分けのつかない細かさの辺が何千本もある）"""
        k = self.scale / pcbnew.PCB_IU_PER_MM
        ox, oy = self.x0 * self.scale, self.y0 * self.scale
        pts = []
        for i in range(chain.PointCount()):
            v = chain.CPoint(i)
            x, y = v.x * k - ox, v.y * k - oy
            if not pts or abs(x - pts[-1][0]) > 0.125 or abs(y - pts[-1][1]) > 0.125:
                pts.append((x, y))
        return pts

    def fill(self, polys, color):
        """塗ったベタ。穴はスリットで外形につないだ 1 本の線（何万もの辺）になっていて、そのまま描くと 1 枚で数秒かかる。
        穴に戻して型紙に外形と穴を描き、型紙どおりに塗る"""
        polys = pcbnew.SHAPE_POLY_SET(polys)
        try:
            polys.Unfracture()
        except TypeError:   # 8.0
            polys.Unfracture(pcbnew.SHAPE_POLY_SET.PM_FAST)
        mask = Image.new("L", (self.w, self.h), 0)
        d = ImageDraw.Draw(mask)
        for i in range(polys.OutlineCount()):
            pts = self.outline(polys.Outline(i))
            if len(pts) > 2:
                d.polygon(pts, fill=255)
            for k in range(polys.HoleCount(i)):
                pts = self.outline(polys.Hole(i, k))
                if len(pts) > 2:
                    d.polygon(pts, fill=0, outline=255)   # 穴の縁の画素は銅
        self.img.paste(color[:3], mask=mask)

    def px(self, mm_len):
        return max(1, int(mm_len * self.scale))


def track_points(t):
    """配線の通る点（mm）。円弧（PCB_ARC）は 5 度ごとの点に（前は両端を結ぶ直線で描いていた）"""
    s, e = t.GetStart(), t.GetEnd()
    ends = [(mm(s.x), mm(s.y)), (mm(e.x), mm(e.y))]
    if not isinstance(t, pcbnew.PCB_ARC):
        return ends
    ctr, r = t.GetCenter(), mm(t.GetRadius())
    a0, sweep = t.GetArcAngleStart().AsRadians(), t.GetAngle().AsRadians()
    n = max(2, math.ceil(abs(math.degrees(sweep)) / 5))
    if n > 72:   # 直線に近い円弧で中心が決まらないときなど
        return ends
    return ends[:1] + [(mm(ctr.x) + r * math.cos(a0 + sweep * i / n), mm(ctr.y) + r * math.sin(a0 + sweep * i / n))
                       for i in range(1, n)] + ends[1:]


def fade(c, amount):
    return tuple(int(v + (255 - v) * amount) for v in c)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("board")
    ap.add_argument("-o", "--out")
    ap.add_argument("--net", action="append", default=[])
    ap.add_argument("--drc", action="store_true")
    ap.add_argument("--ref", action="store_true")
    ap.add_argument("--layers")
    ap.add_argument("--region")
    ap.add_argument("--size", type=int, default=1600)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    path = Path(a.board)
    region = parse_region(a.region) if a.region else None
    if a.region and region is None:
        ap.error(f"--region は 左,上,右,下 の 4 つの数（mm）: {a.region}")
    if not path.is_file():
        sys.stderr.write(f"基板がない: {path}\n")
        return 2
    out = Path(a.out) if a.out else path.with_name(path.stem + "_view.png")
    import kwork
    board = kwork.open_board(path)
    # --net は GND でも /GND でも（回路図の一番上の階層のネットは先頭が「/」）。当たる形に読み替えて、そう言う
    import knetlist
    net_notes, missing = [], False
    for i, pat in enumerate(a.net):
        use, why = knetlist.resolve_pattern(board.GetNetsByName().keys(), pat)
        if why:
            sys.stderr.write(why + "\n")
            net_notes.append(why)
            missing = missing or use == pat
        a.net[i] = use

    cu = [l for l in board.GetEnabledLayers().CuStack()]
    names = {l: board.GetLayerName(l) for l in cu}
    std = {l: pcbnew.BOARD.GetStandardLayerName(l) for l in cu}
    if a.layers:
        want = {w.strip() for w in a.layers.split(",") if w.strip()}
        unknown = sorted(want - set(names.values()) - set(std.values()))
        if unknown or not want:
            sys.stderr.write(f"銅の層 {', '.join(unknown) or '（空）'} は無い。この基板の銅の層: {', '.join(names[l] for l in cu)}\n")
            return 2
        cu = [l for l in cu if names[l] in want or std[l] in want]
    color = {}
    for i, l in enumerate(cu):
        color[l] = LAYER_COLORS.get(std[l], INNER[i % len(INNER)])

    def picked(net):
        return any(knetlist.net_match(net, pat) for pat in a.net)

    # 描く範囲
    if region:
        x0, y0, x1, y1 = region
        bb = board.ComputeBoundingBox(False)
        b = [round(mm(v), 1) for v in (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())]
        if x1 < b[0] or x0 > b[2] or y1 < b[1] or y0 > b[3]:   # 真っ白な画像を「描けた」と言わない
            sys.stderr.write(f"--region {a.region} には何も無い（基板は {b[0]},{b[1]} 〜 {b[2]},{b[3]}）\n")
            return 2
    else:
        bb = board.GetBoardEdgesBoundingBox()
        if bb.GetWidth() == 0:
            bb = board.ComputeBoundingBox(False)
        m = 2.0
        x0, y0, x1, y1 = mm(bb.GetLeft()) - m, mm(bb.GetTop()) - m, mm(bb.GetRight()) + m, mm(bb.GetBottom()) + m
    c = Canvas(x0, y0, x1, y1, a.size)
    dim = 0.8 if a.net else 0.0

    # ベタ（薄く）
    for z in board.Zones():
        if z.GetIsRuleArea():
            continue
        for l in cu:
            if not z.IsOnLayer(l):
                continue
            hi = a.net and picked(z.GetNetname())
            c.fill(z.GetFilledPolysList(l), fade(HIGHLIGHT if hi else color[l], 0.6 if hi else 0.82))
    # 配線禁止の区域（斜線の代わりに枠）
    for z in board.Zones():
        if z.GetIsRuleArea():
            o = z.Outline().Outline(0)
            pts = c.outline(o)
            if len(pts) > 2:
                c.d.polygon(pts, fill=(120, 0, 160, 40), outline=(120, 0, 160))
    # 外形
    # 8.0 の pcbnew は ERROR_LOC を Python に出していないので、TransformShapeToPolygon が使えない。
    # その時は、外形は基板の外形の多角形、パッドは GetEffectivePolygon で描く
    old_api = not hasattr(pcbnew, "ERROR_INSIDE")
    edges = []
    if old_api:
        poly = pcbnew.SHAPE_POLY_SET()
        board.GetBoardPolygonOutlines(poly)
        edges.append(poly)
    else:
        for d in board.GetDrawings():
            if d.GetLayer() == pcbnew.Edge_Cuts and isinstance(d, pcbnew.PCB_SHAPE):
                poly = pcbnew.SHAPE_POLY_SET()
                d.TransformShapeToPolygon(poly, pcbnew.Edge_Cuts, 0, pcbnew.FromMM(0.01), pcbnew.ERROR_INSIDE)
                edges.append(poly)
    for poly in edges:
        for i in range(poly.OutlineCount()):
            o = poly.Outline(i)
            pts = c.outline(o)
            if len(pts) > 1:
                c.d.line(pts + [pts[0]], fill=EDGE, width=2)
    # 配線（裏から）
    for l in reversed(cu):
        for t in board.GetTracks():
            if isinstance(t, pcbnew.PCB_VIA) or t.GetLayer() != l:
                continue
            hi = a.net and picked(t.GetNetname())
            col = HIGHLIGHT if hi else fade(color[l], dim)
            w = c.px(mm(t.GetWidth())) + (2 if hi else 0)
            c.d.line([c.p(x, y) for x, y in track_points(t)], fill=col, width=w, joint="curve")
    # パッド
    for fp in board.GetFootprints():
        for p in fp.Pads():
            layer = next((l for l in cu if p.IsOnLayer(l)), None)
            if layer is None:
                continue
            if old_api:
                poly = p.GetEffectivePolygon()
            else:
                poly = pcbnew.SHAPE_POLY_SET()
                p.TransformShapeToPolygon(poly, layer, 0, pcbnew.FromMM(0.01), pcbnew.ERROR_INSIDE)
            hi = a.net and picked(p.GetNetname())
            for i in range(poly.OutlineCount()):
                o = poly.Outline(i)
                pts = c.outline(o)
                if len(pts) > 2:
                    c.d.polygon(pts, fill=HIGHLIGHT if hi else fade(PAD, dim))
    # ビア
    for t in board.GetTracks():
        if isinstance(t, pcbnew.PCB_VIA):
            x, y = c.p(mm(t.GetPosition().x), mm(t.GetPosition().y))
            r = c.px(mm(t.GetWidth() if old_api else t.GetWidth(pcbnew.F_Cu)) / 2)  # 8.0 は層を取らない
            hi = a.net and picked(t.GetNetname())
            c.d.ellipse([x - r, y - r, x + r, y + r], fill=HIGHLIGHT if hi else fade(VIA, dim))
    # 部品番号と、部品の占める所（中庭の輪郭）
    if a.ref:
        for fp in board.GetFootprints():
            for lay in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
                yard = fp.GetCourtyard(lay)
                for i in range(yard.OutlineCount()):
                    o = yard.Outline(i)
                    pts = c.outline(o)
                    if len(pts) > 2:
                        c.d.line(pts + pts[:1], fill=(90, 90, 200) if lay == pcbnew.F_CrtYd else (200, 120, 60), width=1)
        f = font(max(10, c.px(1.0)))
        for fp in board.GetFootprints():
            x, y = c.p(mm(fp.GetPosition().x), mm(fp.GetPosition().y))
            c.d.text((x, y), fp.GetReference(), fill=(0, 0, 0), font=f, anchor="mm", stroke_width=2, stroke_fill=(255, 255, 255))
    # DRC
    marks = []
    if a.drc:
        d = run_drc(path)
        f = font(max(12, c.px(1.2)))
        for v in d.get("unconnected_items", []):
            its = v.get("items", [])
            if len(its) >= 2:
                p0 = c.p(its[0]["pos"]["x"], its[0]["pos"]["y"])
                p1 = c.p(its[1]["pos"]["x"], its[1]["pos"]["y"])
                c.d.line([p0, p1], fill=RATS, width=3)
                marks.append({"no": len(marks) + 1, "type": "unconnected_items",
                              "pos": its[0]["pos"], "description": " ⇔ ".join(i.get("description", "") for i in its[:2])})
        noise = ("lib_footprint_mismatch", "lib_footprint_issues", "silk_edge_clearance", "silk_overlap",
                 "silk_over_copper")
        for v in d.get("violations", []):
            if v["type"] in noise:
                continue
            pos = v.get("pos") or (v.get("items") or [{}])[0].get("pos")
            if not pos:
                continue
            marks.append({"no": len(marks) + 1, "type": v["type"], "pos": pos, "layer": v.get("layer", ""),
                          "description": v.get("description", "")})
        for v in outside(board):   # KiCad の DRC は外形の外を見ない
            marks.append({"no": len(marks) + 1, "type": "outside_board", "pos": {"x": v["x"], "y": v["y"]}, "layer": "",
                          "description": f"部品 {v['ref']} が" + ("切り抜きの中にある" if v["cutout"] else "基板の外形の外にある")})
        at = {}   # 同じ所の違反は、丸を 1 つにして番号を並べる
        for mk in marks:
            if mk["type"] != "unconnected_items":
                at.setdefault((round(mk["pos"]["x"], 1), round(mk["pos"]["y"], 1)), []).append(mk["no"])
        r, taken = max(8, c.px(1.0)), []
        for (x, y), nos in at.items():
            x, y = c.p(x, y)
            c.d.ellipse([x - r, y - r, x + r, y + r], outline=MARK, width=3)
            label = ",".join(map(str, nos[:4])) + ("…" if len(nos) > 4 else "")
            bx = c.d.textbbox((0, 0), label, font=f, stroke_width=2)
            w, h = bx[2] - bx[0], bx[3] - bx[1]
            for tx, ty in ((r + 2, -r), (r + 2, r - h), (-r - 2 - w, -r), (-r - 2 - w, r - h), (-w / 2, -r - 2 - h), (-w / 2, r + 2)):
                box = (x + tx, y + ty, x + tx + w, y + ty + h)   # ほかの番号と重ならない側へ
                if box[0] >= 0 and box[1] >= 0 and box[2] <= c.w and box[3] <= c.h and not any(
                        box[0] < o[2] and o[0] < box[2] and box[1] < o[3] and o[1] < box[3] for o in taken):
                    break
            else:
                box = (x + r + 2, y - r, x + r + 2 + w, y - r + h)
            taken.append(box)
            c.d.text((box[0] - bx[0], box[1] - bx[1]), label, fill=MARK, font=f, stroke_width=2, stroke_fill=(255, 255, 255))

    try:
        out.resolve().parent.mkdir(parents=True, exist_ok=True)
        c.img.save(out)
    except (OSError, ValueError) as e:   # ValueError: 知らない拡張子
        sys.stderr.write(f"画像を書けなかった: {out}（{oserr.why(e)}）\n")
        return 4
    info = {"image": str(out), "region_mm": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
            "pixels_per_mm": round(c.scale, 3), "layers": [names[l] for l in cu], "nets": a.net, "net_notes": net_notes, "marks": marks}
    if a.json:
        json.dump(info, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        print(f"→ {out}（{c.w}×{c.h} 画素、1mm = {c.scale:.1f} 画素）")
        for mk in marks:
            print(f"  {mk['no']:3d}. {kinds.heading(mk['type'])}  ({mk['pos']['x']:.2f}, {mk['pos']['y']:.2f}) {mk.get('layer', '')} "
                  + " ⇔ ".join(kitrans.japanese(t) for t in mk["description"].split(" ⇔ "))[:100])
    return 1 if missing else 0   # 打ち間違えた --net を、光らせる物が無い画像で済ませない


if __name__ == "__main__":
    sys.exit(main())
