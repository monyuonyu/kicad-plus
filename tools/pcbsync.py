#!/usr/bin/env python3
"""
pcbsync: 回路図の変更を基板に反映する(画面の「回路図から基板を更新」の画面なし版。ローカル道具、2026-09-25)

  kicad-plus pcbsync <回路図.kicad_sch> <基板.kicad_pcb> <出力.kicad_pcb> [--at x,y] [--delete] [--swap] [--dry-run] [--json]
  kicad-plus pcb update-from-schematic [--schematic 回路図] -o 出力 <基板> [--dry-run] [--json]   (kicad-cli 風の別名。
      kicad-cli-plus pcb update-from-schematic も同じ)

  - 回路図にあって基板に無い部品を、フットプリントのライブラリから読み込んで --at の位置(既定: 基板の右外)に並べる
  - 端子のネットを回路図どおりにする(ネット名も。名前の中の「/」は KiCad と同じく {slash} で持つ。
    前の版がそう書かなかった基板は、つながりを保ったまま名前だけそろえる)
  - 「部品表から除く」「実装しない(DNP)」を回路図の記号に合わせる(画面の F8 と同じ)
  - つながりが変わったネットの配線は消す(つながりの違う配線を残すと短絡になるため) → 引き直しが要るネットとして表示
  - 値・フットプリント名の違いは表示(値は直す。フットプリントの差し替えはしない)
  - 欄(Datasheet・MPN など回路図の欄)を写す(--no-fields で写さない)。新しく足す欄は KiCad の F8 と同じく
    隠して F.Fab/B.Fab の部品の原点に置く(シルクに印刷しない)。前の版が見える文字で足した欄も隠す
  - 基板にだけある部品は表示(--delete で消す)
  - 書いたあと回路図ともう一度照合し(部品の有無・値・フットプリント・端子のネット)、さらに本物の DRC の
    --schematic-parity でも照合する(--no-drc で省く)。残りがあれば終了コード 1
  - --dry-run は書かずに変わる所だけ、--json で機械が読む形
  - ファイル形式: 書く基板はこの kicad-plus の土台の KiCad の形式（10.0.6 版なら KiCad 10 の形式）。古い版（KiCad 8
    など）の基板は、その版の kicad-plus のビルドが環境変数 KICAD_PLUS_BUILD_<版>（例 KICAD_PLUS_BUILD_8=
    <8.0.9 版の build のフォルダ>）にあればそれで書き（形式はそのまま）、無ければ書かずに終了コード 3。
    新しい形式で書いてよければ --allow-format-upgrade
  終了コード: 0 = 書いた（照合も一致）・--dry-run、1 = 書いたが照合の残りがある、2 = 使い方の誤り、
              3 = 古い版の形式の基板なので書かなかった
  部品は部品番号で対応させる(画面の F8 の既定は回路図の記号の UUID。番号を振り直した直後は画面で)。
  あとは kicad-plus route で置いて配線する(findspace / place / autoroute)。
"""
import argparse, json, os, re, subprocess, sys, tempfile
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
from pathlib import Path
import pcbnew

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kinds  # noqa: E402
import kitrans  # noqa: E402
import knetlist
import kwork  # noqa: E402
FPLIB = Path("/usr/share/kicad/footprints")
MANDATORY = ("Reference", "Value", "Footprint", "Datasheet", "Description")


def netlist(sch):
    """回路図の部品: 値・フットプリント・欄・端子のネット(knetlist の kicadxml 読み)"""
    d = knetlist.from_sch(str(sch), raw=True)
    comps = {}
    for c in d["components"]:
        comps[c["ref"]] = {"value": c["value"], "fp": c["footprint"],
                           "fields": {k: v for k, v in c["fields"].items() if k not in ("Footprint", "Reference", "Value")},
                           "pins": {p["number"]: p.get("net_raw") or p["net"] for p in c["pins"] if p.get("net")},
                           "exclude_from_bom": "exclude_from_bom" in c.get("properties", {}),
                           "dnp": "dnp" in c.get("properties", {}),
                           "off_board": "exclude_from_board" in c.get("properties", {})}
    return comps


def _field(f, name):
    for fl in f.GetFields():
        if fl.GetName() == name:
            return fl
    return None


def load_footprint(lib, name):
    """本家のライブラリのフットプリント。無ければ None"""
    d = FPLIB / f"{lib}.pretty"
    return pcbnew.FootprintLoad(str(d), name) if lib and (d / f"{name}.kicad_mod").is_file() else None


def place_new_field(f, fl):
    """新しく足した欄を KiCad の「回路図から基板を更新」(F8)と同じ形に: 隠す・部品の面の F.Fab/B.Fab・
    部品の原点・部品の向き・基板の文字の大きさ（KiCad 10.0.6 の board_netlist_updater.cpp）。
    SWIG の FOOTPRINT.SetField は見える文字を F.SilkS の (0, 0) に作るので、そのままだと部品の真ん中に
    MPN などが印刷される（試用のレポート: silk_over_copper 120 件）"""
    fl.SetVisible(False)
    fl.SetLayer(pcbnew.F_Fab if f.GetLayer() == pcbnew.F_Cu else pcbnew.B_Fab)
    fl.SetPosition(f.GetPosition())
    fl.Rotate(f.GetPosition(), f.GetOrientation())
    b = f.GetBoard()
    if b is not None:
        try:
            fl.StyleFromSettings(b.GetDesignSettings(), True)   # 10.0.6
        except TypeError:
            fl.StyleFromSettings(b.GetDesignSettings())         # 8.0.9


def stray_field(f, fl):
    """前の pcbsync が足した形の欄（見える・シルク・部品の原点ちょうど）。KiCad の F8 はこう作らない"""
    return (fl.IsVisible() and fl.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS)
            and fl.GetPosition() == f.GetPosition())


def set_field(f, name, text):
    """欄の値を書く。無ければ隠した欄として足す（place_new_field）"""
    fl = _field(f, name)
    if fl is not None:
        fl.SetText(text)
        return
    try:
        f.SetField(name, text)
    except Exception:   # 8.0.9: 無ければ作る
        fl = pcbnew.PCB_FIELD(f, f.GetNextFieldId(), name)
        fl.SetText(text)
        f.AddField(fl)
    fl = _field(f, name)
    if fl is not None:
        place_new_field(f, fl)


def parity(sch, pcb, board=None):
    """回路図と基板の食い違い(部品の有無・値・フットプリント・端子のネット)。DRC の --schematic-parity と同じ観点"""
    s = {c["ref"]: c for c in knetlist.from_sch(str(sch), raw=True)["components"] if not c["ref"].startswith("#")}
    b = {c["ref"]: c for c in knetlist.from_pcb(str(pcb), board, raw=True)["components"]}
    out = []
    for r in sorted(set(s) - set(b)):
        if "exclude_from_board" not in (s[r].get("properties") or {}):
            out.append({"kind": "missing_footprint" if s[r]["footprint"] else "no_footprint", "ref": r})
    for r in sorted(set(b) - set(s)):
        if not r.startswith(("#", "H", "kibuzzard")) and r != "REF**":
            out.append({"kind": "extra_footprint", "ref": r})
    for r in sorted(set(s) & set(b)):
        if s[r]["value"] != b[r]["value"]:
            out.append({"kind": "value", "ref": r, "sch": s[r]["value"], "pcb": b[r]["value"]})
        if s[r]["footprint"] and s[r]["footprint"] != b[r]["footprint"]:
            out.append({"kind": "footprint", "ref": r, "sch": s[r]["footprint"], "pcb": b[r]["footprint"]})
        # ネット名は KiCad の中の書き方（「/」を {slash}）で比べる。見た目だけで比べると、基板の名前が
        # 「D1/TX」で回路図が「D1{slash}TX」のとき一致と見えるが、DRC の照合は net_conflict を出す
        sp = {p["number"]: p.get("net_raw") or p["net"] for p in s[r]["pins"] if p.get("net")}
        for p in b[r]["pins"]:
            want = sp.get(p["number"])
            have = p.get("net_raw") or p["net"]
            if want and have != want:
                out.append({"kind": "net", "ref": r, "pin": p["number"], "sch": want, "pcb": have})
    return out


def parity_words(x):
    """照合の残り 1 件を文に"""
    ref = x["ref"]
    return {"missing_footprint": f"{ref}: 基板に無い",
            "no_footprint": f"{ref}: 基板に無い（回路図のフットプリントの欄が空）",
            "extra_footprint": f"{ref}: 回路図に無い（--delete で消す）",
            "value": f"{ref}: 値が違う（回路図 {x.get('sch')} / 基板 {x.get('pcb')}）",
            "footprint": f"{ref}: フットプリントが違う（回路図 {x.get('sch')} / 基板 {x.get('pcb')}。--swap で差し替え）",
            "net": f"{ref} の端子 {x.get('pin')}: ネットが違う（回路図 {knetlist.unescape(x.get('sch') or '')}"
                   f" / 基板 {knetlist.unescape(x.get('pcb') or '') or 'なし'}）"}[x["kind"]]


def drc_parity(sch, pcb, pro):
    """本物の DRC(kicad-cli pcb drc --schematic-parity)で照合。基板と回路図を同じ名前で一時の場所に並べる
    (回路図は下の階層ごとシンボリックリンク、できなければ写し)。戻り値: 食い違いの一覧、DRC が動かなければ None"""
    import json as _j, os, shutil
    sch, pcb = Path(sch).resolve(), Path(pcb).resolve()
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        for f in sch.parent.glob("*.kicad_sch"):
            try:
                os.symlink(f, t / f.name)
            except OSError:
                shutil.copy(f, t / f.name)
        root = t / "__parity__.kicad_sch"
        try:
            os.symlink(sch, root)
        except OSError:
            shutil.copy(sch, root)
        if pro and Path(pro).exists():
            shutil.copy(pro, t / "__parity__.kicad_pro")
        shutil.copy(pcb, t / "__parity__.kicad_pcb")
        cli = "kicad-cli-plus" if shutil.which("kicad-cli-plus") else "kicad-cli"
        subprocess.run([cli, "pcb", "drc", "--schematic-parity", "--format", "json", "-o", str(t / "d.json"),
                        str(t / "__parity__.kicad_pcb")], capture_output=True)
        if not (t / "d.json").exists():
            return None
        d = _j.loads((t / "d.json").read_text(encoding="utf-8"))
        return [{"type": v.get("type"), "description": v.get("description"),
                 "items": [i.get("description") for i in v.get("items", [])]} for v in d.get("schematic_parity", [])]


def is_via(t):
    return t.Type() == pcbnew.PCB_VIA_T


def count_words(n):
    return f"{n['track'] + n['via']} 本" + (f"（うちビア {n['via']} 個）" if n["via"] else "")


def ends_on(b, f):
    """[(配線, その端)]: 部品 f の端子の上で終わっている配線"""
    pads = list(f.Pads())
    return [(t, at) for t in b.GetTracks() if not is_via(t) for at in (t.GetStart(), t.GetEnd())
            if any(p.GetNetname() == t.GetNetname() and p.IsOnLayer(t.GetLayer()) and p.HitTest(at) for p in pads)]


def trim(b, loose):
    """部品が無くなって宙に浮いた配線の端から、ほかの配線・端子・ベタにつながる所まで消す → 消した数"""
    gone, dead = {"track": 0, "via": 0}, set()

    def held(net, layers, at, me):
        """at に、me のほかに同じネットの銅がある"""
        for f in b.GetFootprints():
            if any(p.GetNetname() == net and any(p.IsOnLayer(k) for k in layers) and p.HitTest(at) for p in f.Pads()):
                return True
        for z in b.Zones():
            if z.GetNetname() == net and any(z.IsOnLayer(k) and z.HitTestFilledArea(k, at) for k in layers):
                return True
        return any(t.GetNetname() == net and str(t.m_Uuid.AsString()) not in dead and t is not me
                   and str(t.m_Uuid.AsString()) != str(me.m_Uuid.AsString())
                   and any(t.IsOnLayer(k) for k in layers) and t.HitTest(at) for t in b.GetTracks())

    left = list(loose)
    while left:
        t, at = left.pop()
        key = str(t.m_Uuid.AsString())
        if key in dead:
            continue
        layers = [k for k in b.GetEnabledLayers().CuStack() if t.IsOnLayer(k)]
        net = t.GetNetname()
        if is_via(t):   # ビアは、つながる物が 1 つの層だけになったら要らない
            if sum(held(net, [k], at, t) for k in layers) > 1:
                continue
        elif held(net, layers, at, t):
            continue
        dead.add(key)
        gone["via" if is_via(t) else "track"] += 1
        ends = [t.GetPosition()] if is_via(t) else [p for p in (t.GetStart(), t.GetEnd()) if p != at]
        for p in ends:
            for o in b.GetTracks():
                if o.GetNetname() != net or str(o.m_Uuid.AsString()) in dead or not any(o.IsOnLayer(k) for k in layers):
                    continue
                if is_via(o):
                    if o.HitTest(p):
                        left.append((o, o.GetPosition()))
                else:
                    left += [(o, e) for e in (o.GetStart(), o.GetEnd()) if t.HitTest(e)]
    for t in list(b.GetTracks()):
        if str(t.m_Uuid.AsString()) in dead:
            b.Remove(t)
    return gone


def main():
    ap = argparse.ArgumentParser(prog="kicad-plus pcbsync",
                                 description="回路図の変更を基板に反映する(画面の「回路図から基板を更新」F8 の画面なし版)")
    ap.add_argument("files", nargs="+", help="<回路図> <基板> <出力>(kicad-cli 風に <基板> だけでも: 回路図は --schematic か同じ名前)")
    ap.add_argument("--schematic", "-s", help="回路図(省くと基板と同じ名前の .kicad_sch)")
    ap.add_argument("-o", "--output", help="出力の基板")
    ap.add_argument("--at", help="新しい部品を並べ始める位置 x,y(mm)。既定は基板の右外")
    ap.add_argument("--delete", action="store_true", help="基板にだけある部品を消す")
    ap.add_argument("--swap", action="store_true", help="フットプリントが回路図と違う部品を差し替える(位置・向き・面は保つ。その部品の配線は消す)")
    ap.add_argument("--no-fields", action="store_true", help="欄(Datasheet・MPN など)は写さない")
    ap.add_argument("--no-drc", action="store_true", help="書いたあとの DRC の照合(--schematic-parity)を省く")
    ap.add_argument("--dry-run", action="store_true", help="基板を書かず、変わる所だけを表示")
    ap.add_argument("--in-place", action="store_true",
                    help="基板を上書きする(前の版は .kicad-plus/backup/ に。kicad-plus undo で戻す)。出力に基板と同じ名前を渡しても同じ")
    ap.add_argument("--allow-format-upgrade", action="store_true",
                    help="古い版(KiCad 8 など)の基板を、この kicad-plus の版の形式で書いてよい(既定は書かずに終了コード 3)")
    ap.add_argument("--json", action="store_true", help="結果を JSON で(変更・引き直しのネット・照合の残り)")
    a = ap.parse_args()
    if a.at:
        try:
            a.at = tuple(float(v) for v in a.at.split(","))
            assert len(a.at) == 2
        except (ValueError, AssertionError):
            ap.error("--at は x,y の 2 つの数（mm）")
    fs = list(a.files)
    if len(fs) >= 2 and fs[0].endswith(".kicad_pcb") and fs[1].endswith(".kicad_sch"):   # 逆でも取り違えない
        fs[:2] = fs[1], fs[0]
    if len(fs) == 3:
        a.sch, a.pcb, a.out = fs
    elif len(fs) == 2 and (fs[0].endswith(".kicad_sch") or a.schematic is None and not fs[1].endswith(".kicad_pcb")):
        (a.sch, a.pcb), a.out = fs, a.output
    elif len(fs) == 2:
        a.pcb, a.out = fs; a.sch = a.schematic
    else:
        a.pcb = fs[0]; a.sch = a.schematic; a.out = a.output
    if not a.sch:
        a.sch = str(Path(a.pcb).with_suffix(".kicad_sch"))
    if a.in_place:
        if a.out and not kwork.same_file(a.out, a.pcb):
            ap.error("--in-place と別の出力は一緒に使えない")
        a.out = a.pcb
    elif a.out and kwork.same_file(a.out, a.pcb):   # ほかの道具と同じく、同じ名前は上書き（前の版は控える）
        a.in_place, a.out = True, a.pcb
    if not a.out and not a.dry_run:
        ap.error("出力の基板(-o)を指定する(元の基板を上書きするなら --in-place。見るだけなら --dry-run)")
    for f in (a.sch, a.pcb):
        if not Path(f).is_file():
            ap.error(f"ファイルがない: {f}")
    # ファイル形式: このビルドの pcbnew は自分の版の形式でしか書けない（KiCad 10 の pcbnew は KiCad 8 の形式を書けない）。
    # 古い版の基板をそのまま書くと、その版の KiCad では開けなくなる（試用のレポート: 20240108 → 20260206）。
    # その版の kicad-plus のビルド（KICAD_PLUS_BUILD_<版>）があればそれで流し直し、無ければ書かずに止める
    # （--allow-format-upgrade で新しい形式で書く）。書いたあとの文字の置き換えで古い形式に戻すのは、
    # 形式の違い（層の名前・欄・属性の書き方）を全部は戻せないので、しない
    kwork.need_board(a.pcb)
    fv, wv = kwork.file_version(a.pcb), int(getattr(pcbnew, "SEXPR_BOARD_FILE_VERSION", 0) or 0)
    upgrade = None
    if fv and wv and fv < wv and not a.dry_run:
        major, mine = kwork.kicad_major(fv), kwork.kicad_major(wv)
        alt = kwork.other_build(major)
        if alt and not os.environ.get("KICAD_PLUS_REEXEC"):
            env = dict(os.environ, KICAD_LOCAL_BUILD=alt, KICAD_PLUS_REEXEC="1")
            env.pop("PYTHONPATH", None)
            print(f"基板は KiCad {major} の形式（{fv}）なので、KiCad {major} の kicad-plus（{alt}）で書く", file=sys.stderr)
            sys.stdout.flush()
            os.execvpe("kicad-python", ["kicad-python", str(Path(__file__).resolve()), *sys.argv[1:]], env)
        if not a.allow_format_upgrade:
            print(f"書かなかった: 基板 {a.pcb} は KiCad {major} の形式（version {fv}）。この kicad-plus は KiCad {mine} の上に"
                  f"作ったもので、書くと KiCad {mine} の形式（version {wv}）になり、KiCad {major} では開けなくなる。\n"
                  f"  KiCad {major} の形式のまま書くには: KiCad {major} の kicad-plus（8.0.9 版など）を入れ、"
                  f"環境変数 KICAD_PLUS_BUILD_{major} にその build のフォルダを指定する（自動でそちらで書く）。\n"
                  f"  KiCad {mine} の形式にしてよければ --allow-format-upgrade。変わる所を見るだけなら --dry-run（書かない）",
                  file=sys.stderr)
            return 3
        upgrade = {"from": fv, "to": wv, "from_kicad": major, "to_kicad": mine}
    rep = {"added": [], "values": [], "fields": [], "footprints": [], "swapped": [], "pad_nets": [],
           "extra": [], "deleted": [], "missing_library": [], "no_footprint": [], "redo_nets": [], "tracks_removed": 0}
    say = (lambda *x, **k: None) if a.json else print

    comps = netlist(a.sch)
    b = kwork.open_board(a.pcb)
    fps = {f.GetReference(): f for f in b.GetFootprints()}

    # ネット名は KiCad の中の書き方（名前の中の「/」は {slash}。階層の区切りの「/」はそのまま）でそろえる。
    # 前は見た目（{slash} を「/」に戻した名前）でそろえていて、新しく作るネットが「unconnected-(A1-D1/TX-Pad1)」の
    # 形になり、DRC の照合（--schematic-parity）が回路図の「unconnected-(A1-D1{slash}TX-Pad1)」と食い違うと出した
    byname = {str(n): ni for n, ni in b.GetNetsByName().items()}
    def nname(p):
        return p.GetNetname()
    show = knetlist.unescape   # 表示は見た目の名前で

    def netinfo(name):
        ni = byname.get(name) or b.FindNet(name)
        if not ni:
            ni = pcbnew.NETINFO_ITEM(b, name)
            b.Add(ni)
            byname[name] = ni
        return ni

    # 変更前のつながり(ネット → 端子の集合)
    before = {}
    for f in b.GetFootprints():
        for p in f.Pads():
            if nname(p):
                before.setdefault(nname(p), set()).add(f"{f.GetReference()}.{p.GetNumber()}")

    bb = b.GetBoardEdgesBoundingBox()
    x0, y0 = a.at if a.at else (pcbnew.ToMM(bb.GetRight()) + 10, pcbnew.ToMM(bb.GetTop()))
    added = []
    for ref, c in sorted(comps.items()):
        if ref in fps or ref.startswith("#") or c["off_board"]:
            continue
        if not c["fp"]:
            say(f"  × {ref}: フットプリントの欄が空なので基板に足せない（kicad-plus sch set <回路図> {ref} Footprint ライブラリ:名前）")
            rep["no_footprint"].append(ref)
            continue
        lib, _, name = c["fp"].rpartition(":")   # 「:」の無い名前（ライブラリの指定なし）は「無い」に数える
        f = load_footprint(lib, name)
        if f is None:
            say(f"  × {ref}: フットプリント {c['fp']} がライブラリに無い")
            rep["missing_library"].append({"ref": ref, "footprint": c["fp"]})
            continue
        f.SetReference(ref)
        f.SetValue(c["value"])
        f.SetFPIDAsString(c["fp"])
        f.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x0), pcbnew.FromMM(y0 + 8 * len(added))))
        b.Add(f)
        fps[ref] = f
        added.append(ref)
        rep["added"].append({"ref": ref, "value": c["value"], "footprint": c["fp"], "at": [round(x0, 3), round(y0 + 8 * (len(added) - 1), 3)]})
        say(f"  追加 {ref}({c['value']}、{c['fp']})→ ({x0:.1f}, {y0 + 8 * (len(added) - 1):.1f}) に仮置き")

    changed_val = []
    swapped = []
    loose = []   # 消した・差し替えた部品の端子に付いていた配線の端
    for ref, c in comps.items():
        f = fps.get(ref)
        if not f:
            continue
        if f.GetValue() != c["value"]:
            changed_val.append(f"{ref}: {f.GetValue()} → {c['value']}")
            rep["values"].append({"ref": ref, "old": f.GetValue(), "new": c["value"]})
            f.SetValue(c["value"])
        if c["fp"] and f.GetFPIDAsString() != c["fp"]:
            rep["footprints"].append({"ref": ref, "old": f.GetFPIDAsString(), "new": c["fp"], "swap": a.swap})
            if not a.swap:
                say(f"  ! {ref}: フットプリントが回路図と違う(基板 {f.GetFPIDAsString()} / 回路図 {c['fp']})。--swap で差し替え")
            else:
                lib, _, name = c["fp"].rpartition(":")   # 「:」の無い名前（ライブラリの指定なし）は「無い」に数える
                nf = load_footprint(lib, name)
                if nf is None:
                    say(f"  × {ref}: フットプリント {c['fp']} がライブラリに無い")
                    rep["missing_library"].append({"ref": ref, "footprint": c["fp"]})
                else:
                    nf.SetReference(ref)
                    nf.SetValue(f.GetValue())
                    nf.SetFPIDAsString(c["fp"])
                    if f.GetLayer() == pcbnew.B_Cu:
                        nf.Flip(nf.GetPosition(), getattr(pcbnew, "FLIP_DIRECTION_TOP_BOTTOM", False))
                    nf.SetPosition(f.GetPosition())
                    nf.SetOrientation(f.GetOrientation())
                    oldnets = {p.GetNumber(): nname(p) for p in f.Pads()}
                    loose += ends_on(b, f)
                    b.Remove(f)
                    b.Add(nf)
                    for p in nf.Pads():
                        if oldnets.get(p.GetNumber()):
                            p.SetNet(netinfo(oldnets[p.GetNumber()]))
                    say(f"  差し替え {ref}: {f.GetFPIDAsString()} → {c['fp']}(位置・向きはそのまま。配線は引き直し)")
                    swapped.append(ref)
                    rep["swapped"].append(ref)
                    fps[ref] = nf
                    f = nf
        for p in f.Pads():
            want = c["pins"].get(p.GetNumber())
            if want and nname(p) != want:
                rep["pad_nets"].append({"ref": ref, "pad": p.GetNumber(), "old": nname(p), "new": want})
                p.SetNet(netinfo(want))
        # 部品表から除く・実装しない（DNP）は回路図の記号に合わせる（画面の F8 と同じ。違うと DRC の照合が
        # footprint_symbol_mismatch を出す。取付穴は回路図の記号を「部品表から除く」にするのが正しい直し方）
        for flag, key, label in ((pcbnew.FP_EXCLUDE_FROM_BOM, "exclude_from_bom", "部品表から除く"),
                                 (pcbnew.FP_DNP, "dnp", "実装しない(DNP)")):
            want_on = c.get(key, False)
            if bool(f.GetAttributes() & flag) != want_on:
                f.SetAttributes((f.GetAttributes() | flag) if want_on else (f.GetAttributes() & ~flag))
                rep.setdefault("attributes", []).append({"ref": ref, "attribute": key, "value": want_on})
                say(f"  属性 {ref}: 「{label}」を{'付けた' if want_on else '外した'}（回路図の記号に合わせた）"
                    + ("。取付穴など部品表に要らない物なら、回路図の側を kicad-plus sch set <回路図> "
                       f"{ref} --exclude-from-bom にする" if key == "exclude_from_bom" and not want_on else ""))
        if not a.no_fields:
            have = {fl.GetName(): fl.GetText() for fl in f.GetFields()}
            for k, v in c["fields"].items():
                if have.get(k, "") != v and (v or k in have):
                    rep["fields"].append({"ref": ref, "field": k, "old": have.get(k), "new": v})
                    say(f"  欄 {ref}.{k}: {have.get(k)!r} → {v!r}")
                    set_field(f, k, v)
                # 前の版の pcbsync が見える文字で足した欄（F.SilkS の部品の原点）は、KiCad の F8 と同じ隠した欄に直す
                fl = _field(f, k) if k in have else None
                if fl is not None and k not in MANDATORY and stray_field(f, fl):
                    place_new_field(f, fl)
                    rep.setdefault("hidden_fields", []).append({"ref": ref, "field": k})
            if rep.get("hidden_fields") and rep["hidden_fields"][-1]["ref"] == ref:
                names = [h["field"] for h in rep["hidden_fields"] if h["ref"] == ref]
                say(f"  欄を隠した {ref}: {', '.join(names)}（前の pcbsync がシルクの部品の真ん中に見える文字で足していた）")
    for v in changed_val:
        say(f"  値 {v}")

    extra = [r for r in fps if r not in comps and not r.startswith(("#", "H", "kibuzzard"))]
    for r in extra:
        say(f"  基板にだけある部品: {r}" + ("(消した)" if a.delete else ""))
        rep["deleted" if a.delete else "extra"].append(r)
        if a.delete:
            loose += ends_on(b, fps[r])
            b.Remove(fps[r])

    after = {}
    for f in b.GetFootprints():
        for p in f.Pads():
            if nname(p):
                after.setdefault(nname(p), set()).add(f"{f.GetReference()}.{p.GetNumber()}")
    newrefs = set(added)
    # 名前だけが変わったネット（端子の組が同じ。生成元の NC_J_USB_SBU1 → 回路図の unconnected-(J_USB-SBU1-PadA8)
    # など）は、配線・ビア・ベタを新しい名前に移す（消して引き直す必要はない）
    renamed = {}
    for o, pins in before.items():
        if o in after:
            continue
        cand = [n for n, ps in after.items() if ps == pins and n not in before]
        if len(cand) == 1:
            renamed[o] = cand[0]
    if renamed:
        for t in list(b.GetTracks()):
            n = t.GetNetname()
            if n in renamed:
                t.SetNet(netinfo(renamed[n]))
        for z in b.Zones():
            n = z.GetNetname()
            if n in renamed:
                z.SetNet(netinfo(renamed[n]))
        for o, n in sorted(renamed.items()):
            if show(o) == show(n):
                say(f"  ネット名の書き方 {o} → {n}（中の「/」を KiCad の書き方 {{slash}} に。つながりは同じ。配線は残した）")
            else:
                say(f"  ネット名 {show(o)} → {show(n)}（つながりは同じ。配線は残した）")
    rep["renamed_nets"] = [{"old": o, "new": n} for o, n in sorted(renamed.items())]
    # 残る端子が別のネットへ移ったネットは、配線を残すと短絡するので消す。端子が減っただけ・増えただけのネットの
    # 配線は残す（前は部品を 1 個消すと、つながっていた電源や GND の配線とビアが全部消えた。試用の報告 2026-12-22）
    now = {x: n for n, ps in after.items() for x in ps}
    here = {f"{f.GetReference()}.{p.GetNumber()}" for f in b.GetFootprints() for p in f.Pads()}
    redo, moved = [], set()
    for net in (set(before) | set(after)) - set(renamed) - set(renamed.values()):
        old, new = before.get(net, set()), after.get(net, set())
        if any(x in here and now.get(x) != net for x in old):
            moved.add(net)
        # （端子が 1 つだけのネットは引くものが無い）
        if len(new) > 1 and (new - old or net in moved or any(x.split(".")[0] in swapped for x in new)):
            redo.append(net)
    gone = {"track": 0, "via": 0}
    for t in list(b.GetTracks()):
        if t.GetNetname() in moved:
            gone["via" if is_via(t) else "track"] += 1
            b.Remove(t)
    cut = trim(b, loose)
    for k in gone:
        gone[k] += cut[k]
    removed = sum(gone.values())
    if sum(cut.values()):
        say(f"  消した・差し替えた部品の端子で終わっていた配線の切れ端を消した: {count_words(cut)}（ほかの配線は残した）")
    if (rep["added"] or rep["deleted"] or rep["swapped"] or rep["pad_nets"] or removed) and not a.dry_run:
        filled = [z for z in b.Zones() if z.IsFilled() and not z.GetIsRuleArea()]
        if filled:   # 前の端子に合わせたベタのままだと、新しい端子と短絡して見える
            pcbnew.ZONE_FILLER(b).Fill(b.Zones())
            say(f"  ベタを塗り直した: {len(filled)} 面")
            rep["zones_refilled"] = len(filled)
    rep["redo_nets"] = [{"net": show(n), "nodes": sorted(after.get(n, set()))} for n in sorted(redo)]
    rep["tracks_removed"] = removed
    rep["vias_removed"] = gone["via"]
    rep["dry_run"] = a.dry_run
    rep["file_format"] = {"input": fv, "output": None if a.dry_run else wv, "upgraded": upgrade}
    if upgrade:
        say(f"  注意: KiCad {upgrade['from_kicad']} の形式（{fv}）の基板を KiCad {upgrade['to_kicad']} の形式（{wv}）で書く"
            f"（--allow-format-upgrade）。KiCad {upgrade['from_kicad']} では開けなくなる")
    if a.dry_run:
        rc = 0
    else:
        with open(a.pcb, "rb") as f:
            crlf = b"\r\n" in f.read(65536)
        saved = kwork.backup(a.pcb, "pcbsync") if kwork.same_file(a.pcb, a.out) else None
        rep["backup"] = str(saved) if saved else None
        kwork.write_board(a.out, b)
        # 元の基板が CRLF なら CRLF のまま(KiCad の保存は LF。改行コードの違いで全行が差分になった)
        if crlf:
            with open(a.out, "rb") as f:
                data = f.read()
            if b"\r\n" not in data:
                with open(a.out, "wb") as f:
                    f.write(data.replace(b"\n", b"\r\n"))
        # 照合: 書いた基板を回路図ともう一度比べる(DRC の --schematic-parity と同じ観点。残りがあれば終了コード 1)
        rep["parity"] = parity(a.sch, a.out, b)
        rep["drc_parity"] = None if a.no_drc else drc_parity(a.sch, a.out, Path(a.pcb).with_suffix(".kicad_pro"))
        rc = 1 if rep["parity"] or rep["drc_parity"] else 0
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return rc
    print(f"\n引き直しが要るネット({len(redo)}):")
    for net in sorted(redo):
        print(f"  {show(net)}: " + " ".join(sorted(after.get(net, set()))))
    if a.dry_run:
        print(f"(--dry-run: 基板は書いていない。消える配線 {count_words(gone)})")
        return 0
    print(f"消した配線 {count_words(gone)} → {a.out}" + kwork.note(a.out, rep.get("backup")))
    if rep["parity"]:
        print(f"照合: 回路図との食い違いが {len(rep['parity'])} 件残った")
        for x in rep["parity"][:20]:
            print("  " + parity_words(x))
    else:
        print("照合: 回路図と一致(部品の有無・値・フットプリント・端子のネット)")
    if rep["drc_parity"] is None and not a.no_drc:
        print("DRC の照合(--schematic-parity): 動かせなかった")
    elif rep["drc_parity"] is not None:
        print(f"DRC の照合(--schematic-parity): {len(rep['drc_parity'])} 件" + ("" if rep["drc_parity"] else "(一致)"))
        for x in rep["drc_parity"][:20]:
            print(f"  {kinds.heading(x['type'])}: {kitrans.japanese(x['description'])}  "
                  + " / ".join(kitrans.japanese(i) for i in x["items"] if i))
    return rc


if __name__ == "__main__":
    sys.exit(main())
