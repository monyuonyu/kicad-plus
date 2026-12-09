#!/usr/bin/env python3
"""
k3d: 基板の 3D モデルの点検と、無いモデルの代わりの箱(kicad-plus models / step / render から使う。2026-10-20)

  kicad-python k3d.py check <基板> [--json]
      3D モデルの無い(ファイルが見つからない・指定が無い)フットプリントの一覧。あれば終了コード 1
  kicad-python k3d.py boxes <基板> <出力.kicad_pcb> [--height 5] [--field Height]
      無いモデルの代わりに、F.Fab(無ければ F.CrtYd、それも無ければパッド)の外形の箱を STEP で作り、
      その箱をモデルにした基板の写しを書く(元の基板は変えない)。箱の高さは部品の欄 Height(mm)、無ければ --height

  kicad-python k3d.py prepare <基板> <出力.kicad_pcb> [--boxes] [--map 3dmodels.toml] [--height 5]
      割り当て表（3dmodels.toml）のモデルを入れ、--boxes なら残りを箱にした写しを書く（render / step が使う）
  kicad-python k3d.py assign <基板> [出力.kicad_pcb] [--map 3dmodels.toml]
      割り当て表のモデルを基板に書き込む（出力を省くと上書き。前の版は .kicad-plus/backup/ に）

割り当て表（3dmodels.toml。基板の隣に置けば自動で読む。現場のレポート 2026-12-09 の KiCad 2）:
  dirs = ["3d"]                 # 品番（欄 MPN・型番など、無ければ値）と同じ名前の .step/.stp を探すフォルダ
  [ref]       U1 = "3d/ABX00083.step"
  [mpn]       "ABX00083" = "3d/ABX00083.step"
  [value]     "Arduino Nano ESP32" = { file = "3d/ABX00083.step", offset = [0, 0, 0], rotate = [0, 0, 90], scale = [1, 1, 1] }
  [footprint] "Module:Arduino_Nano*" = "3d/ABX00083.step"     # * ? が使える
  道筋はこのファイルからの相対か絶対（~ も可）。優先は ref → mpn → value → footprint → dirs。
  ref・mpn・value・footprint の割り当ては、今のモデルがあっても置き換える（はっきり指定したので）。
  dirs の探索は、モデルが無い・見つからない部品だけに使う。

モデルの場所は ${KICADn_3DMODEL_DIR}・${KISYS3DMOD}(未設定なら /usr/share/kicad/3dmodels)・${KIPRJMOD}・
基板からの相対で探す。.wrl の指定は同じ名前の .step/.stp があれば見つかった扱い(STEP の書き出しと同じ)。
"""
import argparse, fnmatch, json, math, os, re, sys, tomllib
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
from pathlib import Path
import pcbnew

SYS3D = "/usr/share/kicad/3dmodels"
MAP_NAME = "3dmodels.toml"
PN_FIELDS = ("MPN", "型番", "品番", "Manufacturer_Part_Number", "Manufacturer Part Number", "PartNumber", "Part Number", "P/N")
STEP_EXT = (".step", ".stp")


EMBEDDED = set()   # 基板のファイルに埋め込まれたファイルの名前（KiCad 9 以降の kicad-embed://。Zener はモデルを埋め込む）


def load_embedded(path):
    import re as _re
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return
    for blk in _re.findall(r"\(embedded_files(.*?)\n\s*\)\s*\n", text, _re.S):
        EMBEDDED.update(_re.findall(r'\(file\s*\(name "([^"]+)"', blk))
    EMBEDDED.update(_re.findall(r'\(file\s*\(name "([^"]+\.(?:step|stp|wrl|STEP|STP))"', text))


VRML_EXT = (".wrl", ".wrz", ".vrml")
SUBST_EXT = (".step", ".stp", ".STEP", ".STP", ".Step", ".Stp")
MODEL_VAR = re.compile(r"KICAD\d*_3DMODEL_DIR|KISYS3DMOD")


def model_dirs():
    """3D モデルのフォルダの候補: 環境変数 KICADn_3DMODEL_DIR（新しい版が先）・KISYS3DMOD、本家の KiCad の 3dmodels"""
    out = []
    keys = sorted((k for k in os.environ if MODEL_VAR.fullmatch(k)),
                  key=lambda k: -int(re.sub(r"\D", "", k) or 0))
    for k in keys:
        out.append(os.environ[k])
    out.append(SYS3D)
    seen, res = set(), []
    for d in out:
        q = Path(d).expanduser()
        if str(q) not in seen and q.is_dir():
            seen.add(str(q))
            res.append(q)
    return res


def _expand(name, board_dir):
    """モデルの名前 → (環境変数を展開した道筋, 3D モデルのフォルダの変数の後ろの部分（無ければ None）)"""
    rel = None
    m = re.match(r"\$\{(\w+)\}[\\/]?(.*)$|\$\((\w+)\)[\\/]?(.*)$", name)
    if m and MODEL_VAR.fullmatch(m.group(1) or m.group(3)):
        rel = m.group(2) if m.group(1) else m.group(4)
    elif ".3dshapes/" in name.replace("\\", "/"):   # 別の機械の絶対の道筋（…/Lib.3dshapes/部品.wrl）
        rel = name.replace("\\", "/").split("/")
        i = max(j for j, x in enumerate(rel) if x.endswith(".3dshapes"))
        rel = "/".join(rel[i:])
    def var(k, raw):
        if k == "KIPRJMOD":
            return str(board_dir)
        v = os.environ.get(k)
        if v:
            return v
        if MODEL_VAR.fullmatch(k):
            return SYS3D
        return raw
    p = re.sub(r"\$\{(\w+)\}|\$\((\w+)\)", lambda m: var(m.group(1) or m.group(2), m.group(0)), name)
    p = Path(p).expanduser()
    if not p.is_absolute():
        p = Path(board_dir) / p
    return p, rel


def _candidates(name, board_dir):
    """モデルの名前から探す場所（書いてあるとおり → ほかの 3D モデルのフォルダの同じ道筋）"""
    p, rel = _expand(name, board_dir)
    out = [(p, None)]
    if rel:
        for d in model_dirs():
            q = d / rel
            if q != p:
                out.append((q, str(d)))
    return out


def resolve(name, board_dir):
    """モデルのファイル名を実際の場所にする（埋め込みは kicad-embed://名前 のまま）。見つからなければ None。
    ${KICAD8_3DMODEL_DIR} などは、その変数が無くてもほかの版の変数・本家の 3dmodels の同じ道筋を探す。
    .wrl の指定は、.wrl が無くても同じ名前の .step/.stp があれば見つかった扱い"""
    if name.startswith("kicad-embed://"):
        return name if name[len("kicad-embed://"):] in EMBEDDED else None
    for p, _ in _candidates(name, board_dir):
        cands = [p]
        if p.suffix.lower() in VRML_EXT:
            cands += [p.with_suffix(s) for s in SUBST_EXT]
        for c in cands:
            if c.is_file():
                return str(c)
    return None


def is_vrml(name):
    return Path(name.split("?")[0]).suffix.lower() in VRML_EXT


def find_step(name, board_dir):
    """VRML（.wrl）の指定に代わる STEP: 同じフォルダの同じ名前の .step/.stp、無ければ 3D モデルのフォルダ
    （KICADn_3DMODEL_DIR・KISYS3DMOD・本家の 3dmodels）の同じ道筋。→ (道筋, どこで見つけたか) か (None, None)"""
    if name.startswith("kicad-embed://"):
        return None, None
    for p, d in _candidates(name, board_dir):
        for c in [p.with_suffix(s) for s in SUBST_EXT]:
            if c.is_file():
                return str(c), ("同じフォルダ" if d is None else f"3D モデルのフォルダ {d}")
    return None, None


def vrml_file(name, board_dir):
    """VRML の指定の .wrl そのもの（あれば）"""
    for p, _ in _candidates(name, board_dir):
        if p.is_file():
            return str(p)
    return None


_PTS_CACHE = {}


def step_points(path):
    """STEP の CARTESIAN_POINT 全部（mm）。モデルの外形の箱を出すため（曲面の制御点・置き方の点も入るので、
    少し大きめになりうる。入れ子の部品の置き方（変換）は見ない）"""
    if path in _PTS_CACHE:
        return _PTS_CACHE[path]
    pts = []
    try:
        text = Path(path).read_text(errors="replace")
    except OSError:
        return None
    unit = 25.4 if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", text, re.I) else 1.0
    for m in re.finditer(r"CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(\s*([-\d.Ee+]+)\s*,\s*([-\d.Ee+]+)\s*,\s*([-\d.Ee+]+)\s*\)", text):
        pts.append(tuple(float(v) * unit for v in m.groups()))
    _PTS_CACHE[path] = pts or None
    return _PTS_CACHE[path]


def vrml_points(path):
    """VRML（.wrl・.wrz）の Coordinate の点（mm。KiCad の決まりで 1 = 0.1 インチ = 2.54 mm）。
    Transform の拡大・移動は見ない（本家のライブラリの .wrl は使っていない）"""
    if path in _PTS_CACHE:
        return _PTS_CACHE[path]
    try:
        raw = Path(path).read_bytes()
        if raw[:2] == b"\x1f\x8b":
            import gzip
            raw = gzip.decompress(raw)
        text = raw.decode("utf-8", "replace")
    except OSError:
        return None
    pts = []
    for blk in re.findall(r"\bpoint\s*\[([^\]]*)\]", text):
        nums = [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", blk)]
        for i in range(0, len(nums) - 2, 3):
            pts.append((nums[i] * 2.54, nums[i + 1] * 2.54, nums[i + 2] * 2.54))
    _PTS_CACHE[path] = pts or None
    return _PTS_CACHE[path]


def rot(p, rx, ry, rz):
    """点を X → Y → Z の順に回す（度。右手系）"""
    x, y, z = p
    for ang, ax in ((rx, "x"), (ry, "y"), (rz, "z")):
        if not ang:
            continue
        c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        if ax == "x":
            y, z = y * c - z * s, y * s + z * c
        elif ax == "y":
            x, z = x * c + z * s, -x * s + z * c
        else:
            x, y = x * c - y * s, x * s + y * c
    return x, y, z


def transform(p, offset, rotate, scale):
    """KiCad の 3D モデルの置き方（3D の画面 render_3d_opengl.cpp と STEP の書き出し step_pcb_model.cpp で同じ）:
    拡大 → X → Y → Z の回転（どれも角度の符号を逆にして。回転の中心はモデルの原点 = フットプリントの原点）→ ずらす。
    座標はフットプリントの向き 0・表のまま、mm、y は上向き"""
    x, y, z = p[0] * scale[0], p[1] * scale[1], p[2] * scale[2]
    x, y, z = rot((x, y, z), -rotate[0], -rotate[1], -rotate[2])
    return x + offset[0], y + offset[1], z + offset[2]


def model_extent(path, offset=(0, 0, 0), rotate=(0, 0, 0), scale=(1, 1, 1)):
    """モデルのファイル（STEP か VRML）の箱を置き方のあとで → (x0, y0, x1, y1, z0, z1)（フットプリントの座標、
    mm、y は下向き = 基板の画面と同じ）か None"""
    pts = vrml_points(path) if is_vrml(path) else step_points(path)
    if not pts:
        return None
    xs, ys, zs = [p[0] for p in pts], [p[1] for p in pts], [p[2] for p in pts]
    corners = [transform((x, y, z), offset, rotate, scale)
               for x in (min(xs), max(xs)) for y in (min(ys), max(ys)) for z in (min(zs), max(zs))]
    X, Y, Z = [c[0] for c in corners], [-c[1] for c in corners], [c[2] for c in corners]
    return min(X), min(Y), max(X), max(Y), min(Z), max(Z)


# 胴体の無いフットプリント（箱を作らない・高さを求めない）
NOBODY_LABEL = {"mounting_hole": "取付穴", "fiducial": "フィデューシャル", "test_point": "テストポイント",
                "net_tie": "ネットタイ", "logo": "ロゴ・図形（パッドなし・基板のみ）"}
_CONN_REF = re.compile(r"^(J|P|CN|CON|X)\d+", re.I)


def nobody_kind(f):
    """胴体の無い物の種類（mounting_hole / fiducial / test_point / net_tie / logo）か None。
    3D モデルの無いときだけ使う（試用のレポート: --placeholder-boxes が取付穴に φ6.95 の箱を作り、箱のボスとぶつかった）"""
    name = (str(f.GetFPID().GetLibNickname()) + ":" + str(f.GetFPID().GetLibItemName())).lower()
    ref = f.GetReference()
    pads = list(f.Pads())
    if not pads or f.GetAttributes() & getattr(pcbnew, "FP_BOARD_ONLY", 0):
        return "logo"
    if not _CONN_REF.match(ref) and ("mountinghole" in name or "mounting_hole" in name
                                     or re.match(r"^(H|MH)\d+$", ref, re.I) and all(p.GetDrillSize().x > 0 for p in pads)):
        return "mounting_hole"
    if "fiducial" in name or re.match(r"^FID\d", ref, re.I):
        return "fiducial"
    if "testpoint" in name or "test_point" in name or re.match(r"^TP\d", ref, re.I):
        return "test_point"
    try:
        tie = len(f.GetNetTiePadGroups()) > 0
    except Exception:
        tie = False
    if tie or "nettie" in name or "net_tie" in name:
        return "net_tie"
    return None


class MapError(Exception):
    pass


def load_map(pcb, path=None):
    """割り当て表を読む。無ければ None。path を省くと基板の隣の 3dmodels.toml"""
    p = Path(path) if path else Path(pcb).resolve().parent / MAP_NAME
    if not p.is_file():
        if path:
            raise MapError(f"割り当て表が無い: {p}")
        return None
    try:
        d = tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise MapError(f"{p}: 読めない（{e}）")
    base = p.resolve().parent
    m = {"file": str(p), "base": base, "dirs": [], "ref": {}, "mpn": {}, "value": {}, "footprint": {}}
    for k in ("ref", "mpn", "value", "footprint"):
        for key, v in (d.get(k) or {}).items():
            if not isinstance(v, (str, dict)):
                raise MapError(f"{p}: [{k}] {key} は \"ファイル\" か {{ file = \"ファイル\", ... }} で書く")
            e = {"file": v} if isinstance(v, str) else dict(v)
            if not isinstance(e.get("file"), str) or not e["file"]:
                raise MapError(f"{p}: [{k}] {key} に file が無い")
            for t in ("offset", "rotate", "scale"):
                if t in e and (not isinstance(e[t], list) or len(e[t]) != 3):
                    raise MapError(f"{p}: [{k}] {key} の {t} は [x, y, z] の 3 つの数")
            e["path"] = _abs(e["file"], base)
            m[k][key if k != "mpn" else key.lower()] = e
    for x in d.get("dirs") or []:
        m["dirs"].append(_abs(x, base))
    return m


def _abs(f, base):
    q = Path(os.path.expandvars(f)).expanduser()
    return q if q.is_absolute() else base / q


def part_numbers(info):
    out = [v for k in PN_FIELDS for v in [info["fields"].get(k)] if v and v.strip() and v.strip() != "~"]
    if info["value"] and info["value"] != "~":
        out.append(info["value"])
    return [x.strip() for x in out]


def _norm(s):
    return re.sub(r"[^0-9a-z]", "", s.lower())


def search_dirs(pns, dirs):
    """品番と同じ名前（大文字小文字・記号の違いは見ない。品番の後ろに _3D などが付いてもよい）の STEP"""
    files = []
    for d in dirs:
        if d.is_dir():
            files += [f for f in d.rglob("*") if f.suffix.lower() in STEP_EXT and f.is_file()]
    for pn in pns:
        n = _norm(pn)
        if len(n) < 3:
            continue
        exact = [f for f in files if _norm(f.stem) == n]
        if exact:
            return exact[0], pn
        pref = [f for f in files if f.stem.lower().startswith(pn.lower()) and not f.stem[len(pn):len(pn) + 1].isalnum()]
        if pref:
            return sorted(pref)[0], pn
    return None, None


def lookup(info, m):
    """割り当て表から、この部品のモデル → {"by", "key", "path", "found", 変換} か None"""
    if not m:
        return None
    hit = None
    if info["ref"] in m["ref"]:
        hit = ("ref", info["ref"], m["ref"][info["ref"]])
    if not hit:
        for pn in part_numbers(info):
            if pn.lower() in m["mpn"]:
                hit = ("mpn", pn, m["mpn"][pn.lower()])
                break
    if not hit and info["value"] in m["value"]:
        hit = ("value", info["value"], m["value"][info["value"]])
    if not hit:
        for pat, e in m["footprint"].items():
            if fnmatch.fnmatchcase(info["footprint"], pat) or fnmatch.fnmatchcase(info["footprint"].split(":")[-1], pat):
                hit = ("footprint", pat, e)
                break
    if hit:
        by, key, e = hit
        return {"by": by, "key": key, "path": str(e["path"]), "found": e["path"].is_file(),
                "offset": e.get("offset"), "rotate": e.get("rotate"), "scale": e.get("scale")}
    if info["status"] in ("missing", "none") and m["dirs"]:
        f, pn = search_dirs(part_numbers(info), m["dirs"])
        if f:
            return {"by": "dirs", "key": pn, "path": str(f), "found": True}
    return None


def apply_map(b, rows, m, name=str):
    """割り当て表のモデルを基板の部品に入れる（見つからないファイルは入れない）。入れた行を返す。
    name: 基板に書くモデルの名前（既定は絶対の道筋）"""
    fps = {f.GetReference(): f for f in b.GetFootprints()}
    done = []
    for r in rows:
        mp = r.get("mapped")
        if not mp or not mp["found"]:
            continue
        f = fps[r["ref"]]
        f.Models().clear()
        x = pcbnew.FP_3DMODEL()
        x.m_Filename = name(mp["path"])
        for attr, key in (("m_Offset", "offset"), ("m_Rotation", "rotate"), ("m_Scale", "scale")):
            if mp.get(key):
                setattr(x, attr, pcbnew.VECTOR3D(*[float(v) for v in mp[key]]))
        f.Models().push_back(x)
        r["status"] = "ok"
        r["models"] = [{"file": mp["path"], "found": mp["path"], "shown": True}]
        done.append(r)
    return done


def field(f, name):
    for fl in f.GetFields():
        if fl.GetName().lower() == name.lower():
            return fl.GetText()
    return None


def scan(b, board_dir, m=None):
    """フットプリントごとに: models(指定と見つかった場所)、状態 ok / missing / none"""
    res = []
    for f in b.GetFootprints():
        ref = f.GetReference()
        ms = [m for m in f.Models()]
        shown = [m for m in ms if m.m_Show]
        info = {"ref": ref, "footprint": f.GetFPIDAsString(), "value": f.GetValue(),
                "fields": {fl.GetName(): fl.GetText() for fl in f.GetFields()},
                "side": "bottom" if f.IsFlipped() else "top", "pads": len(list(f.Pads())),
                "models": [{"file": m.m_Filename, "found": resolve(m.m_Filename, board_dir), "shown": bool(m.m_Show)} for m in ms]}
        board_only = bool(f.GetAttributes() & getattr(pcbnew, "FP_BOARD_ONLY", 0))
        # VRML（.wrl）は STEP に入らない（KiCad の STEP の書き出しは VRML を使えない）。代わりの STEP があるか
        for mi in info["models"]:
            if mi["found"] and is_vrml(mi["file"]):
                mi["vrml"] = True
                mi["step"] = find_step(mi["file"], board_dir)[0] if is_vrml(mi["found"]) else mi["found"]
        if any(m["found"] for m in info["models"] if m["shown"]):
            info["status"] = "ok"
            info["vrml_only"] = all(m.get("vrml") and not m.get("step") for m in info["models"] if m["shown"] and m["found"])
        elif shown:
            info["status"] = "missing"      # 指定はあるが、ファイルが無い
        elif ms:
            info["status"] = "hidden"       # 指定はあるが全部「表示しない」(意図したもの)
        elif info["pads"] and not board_only:
            info["status"] = "none"         # 指定が無い
        else:
            info["status"] = "skip"         # パッドの無い物・基板のみ(ロゴ・取り付け穴など)
        if info["status"] in ("none", "missing") and nobody_kind(f):
            info["status"] = "nobody"       # 胴体の無い物（取付穴・フィデューシャル・テストポイント・ネットタイ）
            info["nobody"] = nobody_kind(f)
        if info["status"] not in ("skip", "nobody"):
            info["mapped"] = lookup(info, m)
        res.append(info)
    return res


def local_pts(f, layers):
    """フットプリントの層 layers の図形の点を、表・回転 0 の部品の座標(mm、y は下向き)で"""
    pos = f.GetPosition()
    a = math.radians(f.GetOrientationDegrees())
    ca, sa = math.cos(a), math.sin(a)
    flip = f.IsFlipped()
    def tolocal(x, y):
        dx, dy = pcbnew.ToMM(x - pos.x), pcbnew.ToMM(y - pos.y)
        # 画面の y は下向きなので、角度 a の回転を戻すのは (dx, dy) を -a … KiCad の向きは反時計回りが正
        lx = dx * ca - dy * sa
        ly = dx * sa + dy * ca
        return (lx, -ly) if flip else (lx, ly)
    pts = []
    for it in f.GraphicalItems():
        if it.GetLayer() not in layers or not isinstance(it, pcbnew.PCB_SHAPE):
            continue
        sh = it.GetShape()
        if sh == pcbnew.SHAPE_T_POLY:
            ps = it.GetPolyShape()
            for i in range(ps.TotalVertices()):
                v = ps.CVertex(i)
                pts.append(tolocal(v.x, v.y))
        elif sh in (pcbnew.SHAPE_T_SEGMENT, pcbnew.SHAPE_T_RECT):
            s, e = it.GetStart(), it.GetEnd()
            pts += [tolocal(s.x, s.y), tolocal(e.x, e.y)]
            if sh == pcbnew.SHAPE_T_RECT:
                pts += [tolocal(s.x, e.y), tolocal(e.x, s.y)]
        else:   # 円・円弧・曲線は外接の箱の角
            bb = it.GetBoundingBox()
            for x in (bb.GetLeft(), bb.GetRight()):
                for y in (bb.GetTop(), bb.GetBottom()):
                    pts.append(tolocal(x, y))
    return pts


def outline(f):
    """箱の底面(部品の座標の長方形 x0,y0,x1,y1)と、どこから取ったか"""
    for name, layers in (("F.Fab", (pcbnew.F_Fab, pcbnew.B_Fab)), ("F.CrtYd", (pcbnew.F_CrtYd, pcbnew.B_CrtYd))):
        pts = local_pts(f, layers)
        if len(pts) >= 2:
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            if max(xs) - min(xs) > 0.01 and max(ys) - min(ys) > 0.01:
                return (min(xs), min(ys), max(xs), max(ys)), name
    pos = f.GetPosition()
    bb = None
    for p in f.Pads():
        pb = p.GetBoundingBox()
        bb = pb if bb is None else (bb.Merge(pb) or bb)
    if bb is None:
        return None, None
    # パッドの外接の箱は回転を戻していないので、0/90/180/270 度以外ではやや大きめ
    f2pts = []
    a = math.radians(f.GetOrientationDegrees()); ca, sa = math.cos(a), math.sin(a)
    for x in (bb.GetLeft(), bb.GetRight()):
        for y in (bb.GetTop(), bb.GetBottom()):
            dx, dy = pcbnew.ToMM(x - pos.x), pcbnew.ToMM(y - pos.y)
            lx, ly = dx * ca - dy * sa, dx * sa + dy * ca
            f2pts.append((lx, -ly) if f.IsFlipped() else (lx, ly))
    xs, ys = [p[0] for p in f2pts], [p[1] for p in f2pts]
    return (min(xs), min(ys), max(xs), max(ys)), "pads"


def step_box(path, x0, y0, x1, y1, h, name="placeholder"):
    """直方体の STEP(AP214。mm)。x0..x1, y0..y1 はモデルの座標(y は上向き)、z は 0..h。色は薄い紫(仮の印)"""
    ents = []
    def e(s):
        ents.append(s)
        return f"#{len(ents)}"
    def pt(p): return e(f"CARTESIAN_POINT('',({p[0]:.6f},{p[1]:.6f},{p[2]:.6f}))")
    def dr(d): return e(f"DIRECTION('',({d[0]:.6f},{d[1]:.6f},{d[2]:.6f}))")
    base = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]       # 上から見て反時計回り
    V = {}
    for i, (x, y) in enumerate(base):
        for k, z in ((0, 0.0), (1, h)):
            V[(i, k)] = (e(f"VERTEX_POINT('',{pt((x, y, z))})"), (x, y, z))
    E = {}
    def edge(a, b):
        if (b, a) in E:
            return E[(b, a)], ".F."
        if (a, b) not in E:
            pa, pb = V[a][1], V[b][1]
            d = [pb[j] - pa[j] for j in range(3)]
            L = math.sqrt(sum(c * c for c in d))
            ln = e(f"LINE('',{pt(pa)},{e(f'VECTOR({chr(39)}{chr(39)},{dr([c / L for c in d])},{L:.6f})')})")
            E[(a, b)] = e(f"EDGE_CURVE('',{V[a][0]},{V[b][0]},{ln},.T.)")
        return E[(a, b)], ".T."
    def face(loop, origin, normal, xdir):
        oes = []
        for i in range(len(loop)):
            ec, sense = edge(loop[i], loop[(i + 1) % len(loop)])
            oes.append(e(f"ORIENTED_EDGE('',*,*,{ec},{sense})"))
        el = e(f"EDGE_LOOP('',({','.join(oes)}))")
        fb = e(f"FACE_OUTER_BOUND('',{el},.T.)")
        ax = e(f"AXIS2_PLACEMENT_3D('',{pt(origin)},{dr(normal)},{dr(xdir)})")
        pl = e(f"PLANE('',{ax})")
        return e(f"ADVANCED_FACE('',({fb}),{pl},.T.)")
    n = len(base)
    faces = [face([(i, 1) for i in range(n)], (x0, y0, h), (0, 0, 1), (1, 0, 0)),           # 上(外向き +Z、反時計回り)
             face([(i, 0) for i in reversed(range(n))], (x0, y0, 0), (0, 0, -1), (1, 0, 0))]  # 下
    for i in range(n):
        j = (i + 1) % n
        (xa, ya), (xb, yb) = base[i], base[j]
        L = math.hypot(xb - xa, yb - ya)
        tx, ty = (xb - xa) / L, (yb - ya) / L
        faces.append(face([(i, 0), (j, 0), (j, 1), (i, 1)], (xa, ya, 0), (ty, -tx, 0), (tx, ty, 0)))
    shell = e(f"CLOSED_SHELL('',({','.join(faces)}))")
    solid = e(f"MANIFOLD_SOLID_BREP('{name}',{shell})")
    # 単位と製品の構造
    lu = e("( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) )")
    au = e("( NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.) )")
    su = e("( NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT() )")
    unc = e(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-07),{lu},'distance_accuracy_value','confusion accuracy')")
    ctx = e(f"( GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({unc})) "
            f"GLOBAL_UNIT_ASSIGNED_CONTEXT(({lu},{au},{su})) REPRESENTATION_CONTEXT('Context #1','3D Context with UNIT and UNCERTAINTY') )")
    orig = e(f"AXIS2_PLACEMENT_3D('',{pt((0, 0, 0))},{dr((0, 0, 1))},{dr((1, 0, 0))})")
    rep = e(f"ADVANCED_BREP_SHAPE_REPRESENTATION('',({orig},{solid}),{ctx})")
    actx = e("APPLICATION_CONTEXT('core data for automotive mechanical design processes')")
    e(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,{actx})")
    mctx = e(f"PRODUCT_CONTEXT('',{actx},'mechanical')")
    prod = e(f"PRODUCT('{name}','{name}','',({mctx}))")
    pdf = e(f"PRODUCT_DEFINITION_FORMATION('','',{prod})")
    pdc = e(f"PRODUCT_DEFINITION_CONTEXT('part definition',{actx},'design')")
    pd = e(f"PRODUCT_DEFINITION('design','',{pdf},{pdc})")
    pds = e(f"PRODUCT_DEFINITION_SHAPE('','',{pd})")
    e(f"SHAPE_DEFINITION_REPRESENTATION({pds},{rep})")
    col = e("COLOUR_RGB('',0.75,0.55,0.85)")
    fas = e(f"FILL_AREA_STYLE('',(FILL_AREA_STYLE_COLOUR('',{col})))")
    sss = e(f"SURFACE_SIDE_STYLE('',(SURFACE_STYLE_FILL_AREA({fas})))")
    psa = e(f"PRESENTATION_STYLE_ASSIGNMENT((SURFACE_STYLE_USAGE(.BOTH.,{sss})))")
    si = e(f"STYLED_ITEM('color',({psa}),{solid})")
    e(f"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',({si}),{ctx})")
    body = "\n".join(f"#{i + 1}={s};" for i, s in enumerate(ents))
    Path(path).write_text(
        "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('placeholder box'),'2;1');\n"
        f"FILE_NAME('{name}.step','2026-01-01T00:00:00',(''),(''),'kicad-plus k3d','kicad-plus k3d','');\n"
        "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n"
        f"{body}\nENDSEC;\nEND-ISO-10303-21;\n")


def show(rows, as_json):
    bad = [r for r in rows if r["status"] in ("missing", "none")]
    if as_json:
        print(json.dumps({"ok": not bad, "missing": [r for r in rows if r["status"] == "missing"],
                          "no_model": [r for r in rows if r["status"] == "none"],
                          "vrml_only": [r["ref"] for r in rows if r.get("vrml_only")],
                          "no_body": [{"ref": r["ref"], "kind": r["nobody"]} for r in rows if r["status"] == "nobody"],
                          "counts": {s: sum(1 for r in rows if r["status"] == s) for s in ("ok", "missing", "none", "hidden", "skip", "nobody")}},
                         ensure_ascii=False, indent=1))
        return bad
    n_ok = sum(1 for r in rows if r["status"] == "ok")
    vo = [r["ref"] for r in rows if r.get("vrml_only")]
    if vo:
        print(f"参考: 3D モデルが VRML（.wrl）だけの部品 {len(vo)} 個（{', '.join(vo[:8])}{' …' if len(vo) > 8 else ''}）。"
              "画像には出るが STEP には入らない（kicad-plus step は外形の箱にする）", file=sys.stderr)
    if not bad:
        print(f"3D モデル: {n_ok} 個すべて見つかった")
        return bad
    print(f"注意: 3D モデルの無いフットプリントが {len(bad)} 個(見つかったもの {n_ok} 個)。STEP・3D 画像ではこれらの胴体が抜ける"
          "(--placeholder-boxes で外形の箱に置き換えられる)", file=sys.stderr)
    # 多いときは、どこが無いのかでまとめて、例だけ出す（部品ライブラリの無い機械で 1 部品 1 行が何十行も並び、
    # 本命のエラーが埋もれた。試用レポート 2026-12-05 の K2）。全部は kicad-plus models で
    show_all = os.environ.get("KJP_3D_ALL") == "1"
    if len(bad) <= 8 or show_all:
        for r in bad:
            what = "ファイルが無い: " + ", ".join(m["file"] for m in r["models"] if m["shown"]) if r["status"] == "missing" else "モデルの指定が無い"
            print(f"  {r['ref']:8s} {r['footprint']}  {what}", file=sys.stderr)
        return bad
    groups = {}
    for r in bad:
        if r["status"] == "missing":
            files = [m["file"] for m in r["models"] if m["shown"]] or ["?"]
            top = files[0].split("/")[0] if files[0].startswith("${") else os.path.dirname(files[0]) or "."
            key = "ファイルが無い（%s）" % top
        else:
            key = "モデルの指定が無い"
        groups.setdefault(key, []).append(r["ref"])
    for key, refs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        more = f" ほか {len(refs) - 6} 個" if len(refs) > 6 else ""
        print(f"  {key}: {len(refs)} 個（{', '.join(refs[:6])}{more}）", file=sys.stderr)
    if any(k.startswith("ファイルが無い（${KICAD") for k in groups):
        print("  （${KICAD...3DMODEL_DIR} の物は本家の 3D モデル集（kicad-packages3d。apt の kicad-packages3d）を入れると見つかる）", file=sys.stderr)
    print("  1 個ずつの一覧: kicad-plus models <基板>", file=sys.stderr)
    return bad


def print_all(d):
    """部品ごとの一覧（状態ごとにまとめ、あり は部品番号だけ）"""
    comps = [r for r in d["components"] if r["label"] != "対象外"]
    order = ("見つからない", "なし", "割り当て", "非表示", "あり")
    counts = {k: sum(1 for r in comps if r["label"] == k) for k in order}
    print("3D モデル: " + "、".join(f"{k} {n}" for k, n in counts.items() if n) + (f"（割り当て表 {d['map']}）" if d["map"] else ""))
    for k in order:
        rs = [r for r in comps if r["label"] == k]
        if not rs:
            continue
        if k == "あり":
            print(f"  あり({len(rs)}): " + " ".join(r["ref"] for r in rs))
            vo = [r["ref"] for r in rs if r.get("vrml_only")]
            if vo:
                print(f"    うち VRML（.wrl）だけ({len(vo)}): {' '.join(vo)}（STEP には入らない。kicad-plus step は箱にする）")
            continue
        for r in rs:
            print(f"  {k:6s} {r['ref']:8s} {r['footprint']}  {r['value']}  {r['detail']}")
    if counts["見つからない"] or counts["なし"]:
        print(f"  （メーカーの STEP は、基板の隣の {MAP_NAME} で部品番号・品番・値・フットプリントに割り当てられる。"
              "書き方は kicad-plus models --help）")


def model_path_for(path, board_dir):
    """基板に書くモデルの道筋: 基板のフォルダの中なら ${KIPRJMOD}/相対、外なら絶対"""
    p = Path(path).resolve()
    try:
        return "${KIPRJMOD}/" + p.relative_to(Path(board_dir).resolve()).as_posix()
    except ValueError:
        return str(p)


def assign(a, b, rows, m):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import kwork
    if not m:
        print(f"割り当て表が無い（{Path(a.pcb).resolve().parent / MAP_NAME}。--map で指定できる）", file=sys.stderr)
        return 2
    bdir = Path(a.pcb).resolve().parent
    done = apply_map(b, rows, m, lambda p: model_path_for(p, bdir))
    missing = [r for r in rows if r.get("mapped") and not r["mapped"]["found"]]
    inplace = kwork.in_place(a.pcb, a.out)
    out = a.pcb if inplace else a.out
    saved = kwork.backup(a.pcb, "models") if inplace and done else None
    if done:
        pcbnew.SaveBoard(out, b)
    if a.json:
        print(json.dumps({"assigned": [{"ref": r["ref"], **r["mapped"]} for r in done],
                          "not_found": [{"ref": r["ref"], **r["mapped"]} for r in missing],
                          "output": out if done else None, "backup": str(saved) if saved else None}, ensure_ascii=False, indent=1))
    else:
        for r in done:
            print(f"  割り当て {r['ref']:8s} {model_path_for(r['mapped']['path'], bdir)}（{r['mapped']['by']}: {r['mapped']['key']}）")
        for r in missing:
            print(f"  ! {r['ref']:8s} 割り当て表のファイルが無い: {r['mapped']['path']}")
        print(f"→ {out}（{len(done)} 個に割り当てた）" + kwork.note(out, saved) if done else "割り当てる部品が無かった（基板は書いていない）")
    return 1 if missing else 0


def status_label(r):
    """一覧の 1 行の状態（あり / 割り当て / ファイルが見つからない / 指定なし）"""
    mp = r.get("mapped")
    if mp and mp["found"]:
        return "割り当て", f"{mp['path']}（{MAP_NAME} の {mp['by']}: {mp['key']}）"
    if mp:
        return "見つからない", f"割り当て表のファイルが無い: {mp['path']}（{mp['by']}: {mp['key']}）"
    if r["status"] == "ok":
        f = next((m for m in r["models"] if m["shown"] and m["found"]), {})
        if r.get("vrml_only"):
            return "あり", f.get("file", "") + "（VRML だけ。STEP には入らない。kicad-plus step は箱にする）"
        if f.get("vrml") and f.get("step"):
            return "あり", f.get("file", "") + f"（STEP では {f['step']}）"
        return "あり", f.get("file", "")
    if r["status"] == "missing":
        return "見つからない", "ファイルが無い: " + ", ".join(m["file"] for m in r["models"] if m["shown"])
    if r["status"] == "none":
        return "なし", "モデルの指定が無い"
    if r["status"] == "hidden":
        return "非表示", "指定はあるが表示しない"
    if r["status"] == "nobody":
        return "対象外", NOBODY_LABEL[r["nobody"]]
    return "対象外", "パッドの無い物・基板のみ"


def rows_json(rows, m):
    out = []
    for r in rows:
        lab, detail = status_label(r)
        out.append({"ref": r["ref"], "footprint": r["footprint"], "value": r["value"], "side": r["side"],
                    "status": r["status"], "label": lab, "detail": detail, "mapped": r.get("mapped"),
                    "vrml_only": bool(r.get("vrml_only")), "no_body": r.get("nobody"),
                    "models": r["models"]})
    return {"map": m["file"] if m else None, "components": out}


def main():
    ap = argparse.ArgumentParser(description="3D モデルの点検・割り当て表・代わりの箱")
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("check", prog="kicad-plus models", formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    c.add_argument("pcb"); c.add_argument("--json", action="store_true")
    c.add_argument("--all", action="store_true", help="部品ごとの一覧(あり・割り当て・見つからない・なし)")
    c.add_argument("--map", help=f"割り当て表(既定は基板の隣の {MAP_NAME})")
    x = sp.add_parser("boxes"); x.add_argument("pcb"); x.add_argument("out")
    pr = sp.add_parser("prepare"); pr.add_argument("pcb"); pr.add_argument("out")
    pr.add_argument("--boxes", action="store_true", help="割り当て後も無いモデルを箱に")
    pr.add_argument("--step", action="store_true",
                    help="STEP 用: VRML（.wrl）のモデルを同じ名前の STEP に差し替え、無ければ箱に（KiCad の STEP は VRML を使えない）")
    asg = sp.add_parser("assign"); asg.add_argument("pcb"); asg.add_argument("out", nargs="?")
    asg.add_argument("--map"); asg.add_argument("--json", action="store_true")
    for q in (x, pr):
        q.add_argument("--height", type=float, default=5.0, help="欄が無い部品の箱の高さ mm(既定 5)")
        q.add_argument("--field", default="Height", help="高さを読む部品の欄の名前(既定 Height。値は mm、単位の mm は付けてもよい)")
        q.add_argument("--map", help=f"割り当て表(既定は基板の隣の {MAP_NAME})")
        q.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        m = load_map(a.pcb, a.map)
    except MapError as e:
        print(e, file=sys.stderr)
        return 2
    b = pcbnew.LoadBoard(a.pcb)
    bdir = Path(a.pcb).resolve().parent
    load_embedded(a.pcb)
    rows = scan(b, bdir, m)
    if a.cmd == "check":
        if a.all:
            d = rows_json(rows, m)
            bad = [r for r in d["components"] if r["label"] in ("見つからない", "なし")]
            if a.json:
                print(json.dumps(d, ensure_ascii=False, indent=1))
            else:
                print_all(d)
            return 1 if bad else 0
        # 割り当て表で見つかる物は、無い物に数えない
        apply_map(b, rows, m)
        return 1 if show(rows, a.json) else 0
    if a.cmd == "assign":
        return assign(a, b, rows, m)
    boxes = a.cmd == "boxes" or a.boxes
    stepmode = a.cmd == "prepare" and a.step
    out = Path(a.out).resolve()
    mapped = apply_map(b, rows, m)
    notes = []
    for r in mapped:
        notes.append(f"  割り当て {r['ref']:8s} {r['mapped']['path']}（{r['mapped']['by']}: {r['mapped']['key']}）")
    for r in rows:
        mp = r.get("mapped")
        if mp and not mp["found"]:
            notes.append(f"  注意 {r['ref']:8s} 割り当て表のファイルが無い: {mp['path']}")
    mdir = out.parent / (out.stem + ".boxes")
    mdir.mkdir(parents=True, exist_ok=True)
    fps = {f.GetReference(): f for f in b.GetFootprints()}

    def copy_model(src, filename=None):
        x = pcbnew.FP_3DMODEL()
        x.m_Filename = filename or src.m_Filename
        for attr in ("m_Offset", "m_Rotation", "m_Scale"):
            v = getattr(src, attr)
            setattr(x, attr, pcbnew.VECTOR3D(v.x, v.y, v.z))
        x.m_Show = src.m_Show
        try:
            x.m_Opacity = src.m_Opacity
        except AttributeError:
            pass
        return x

    def make_box(r, f, ext=None, src_hint=None):
        """箱の STEP を作ってモデルにする。ext は VRML の座標の箱（フットプリントの座標、y 下向き）"""
        hs = field(f, a.field)
        h, hsrc = None, None
        if hs:
            try:
                h, hsrc = float(re.sub(r"\s*mm\s*$", "", hs)), f"欄 {a.field}"
            except ValueError:
                pass
        if ext:
            x0, y0, x1, y1 = ext[:4]
            src = src_hint or "VRML の座標"
            if h is None and ext[5] > 0:
                h, hsrc = round(ext[5], 3), src_hint or "VRML の座標"
        else:
            box, src = outline(f)
            if not box:
                return None
            x0, y0, x1, y1 = box
        if h is None:
            h, hsrc = a.height, f"既定 {a.height:g} mm（--height）"
        p = mdir / (re.sub(r"[^\w.-]", "_", r["ref"]) + ".step")
        step_box(p, x0, -y1, x1, -y0, h, re.sub(r"[^\w.-]", "_", r["ref"]))
        # 見つからない指定は消して(STEP の書き出しの「見つからない」を繰り返さない)、箱だけにする
        f.Models().clear()
        x = pcbnew.FP_3DMODEL()
        x.m_Filename = str(p)
        f.Models().push_back(x)
        return {"ref": r["ref"], "from": src, "height": h, "height_from": hsrc,
                "size": [round(x1 - x0, 3), round(y1 - y0, 3)], "file": str(p)}

    made, subst, vrml_boxes, skipped = [], [], [], []
    for r in rows:
        f = fps[r["ref"]]
        if r["status"] == "nobody":
            skipped.append({"ref": r["ref"], "kind": r["nobody"], "label": NOBODY_LABEL[r["nobody"]]})
            continue
        if r in mapped or not f.Models().size():
            continue
        # 写しは別の場所に書くので、見つかったモデルは見つかった場所（絶対）に書き換える（${KIPRJMOD}・相対・
        # 別の版の ${KICAD8_3DMODEL_DIR} を、この機械で見つけた所に）。STEP 用なら VRML を STEP に差し替える
        ms = [copy_model(x) for x in f.Models()]
        new, vrml_left = [], []
        for x, info in zip(ms, r["models"]):
            if info["found"] and not info["found"].startswith("kicad-embed://"):
                if stepmode and info.get("vrml"):
                    if info.get("step"):
                        how = find_step(info["file"], bdir)[1]
                        x = copy_model(x, info["step"])
                        x.m_Scale = pcbnew.VECTOR3D(1, 1, 1)   # KiCad の差し替えと同じく、VRML の拡大は使わない
                        subst.append({"ref": r["ref"], "from": info["file"], "to": info["step"], "where": how})
                    elif info["shown"]:
                        vrml_left.append((x, info))
                        continue
                else:
                    x.m_Filename = info["found"]
            new.append(x)
        f.Models().clear()
        for x in new:
            f.Models().push_back(x)
        if vrml_left and not any(x.m_Show for x in new):
            x, info = vrml_left[0]
            wrl = vrml_file(info["file"], bdir)
            o, rt, sc = ((v.x, v.y, v.z) for v in (x.m_Offset, x.m_Rotation, x.m_Scale))
            ext = model_extent(wrl, o, rt, sc) if wrl else None
            bx = make_box(r, f, ext if ext and ext[2] - ext[0] > 0.01 and ext[3] - ext[1] > 0.01 else None)
            if bx:
                bx["vrml"] = info["file"]
                vrml_boxes.append(bx)
    for r in rows:
        if not boxes or r["status"] not in ("missing", "none") or (r.get("mapped") or {}).get("found"):
            continue
        bx = make_box(r, fps[r["ref"]])
        if bx:
            made.append(bx)
    pcbnew.SaveBoard(str(out), b)
    if a.json:
        print(json.dumps({"boxes": made, "vrml_substituted": subst, "vrml_boxes": vrml_boxes, "no_body_skipped": skipped,
                          "mapped": [{"ref": r["ref"], **r["mapped"]} for r in mapped], "out": str(out)},
                         ensure_ascii=False, indent=1))
    else:
        for n in notes:
            print(n, file=sys.stderr)
        for x in subst:
            print(f"  VRML→STEP {x['ref']:8s} {x['to']}（{x['where']}）", file=sys.stderr)
        for x in vrml_boxes:
            print(f"  箱 {x['ref']:8s} {x['size'][0]}×{x['size'][1]}×{x['height']} mm（VRML だけで STEP が無い。"
                  f"外形は {x['from']}、高さは {x['height_from']}）", file=sys.stderr)
        for x in made:
            print(f"  箱 {x['ref']:8s} {x['size'][0]}×{x['size'][1]}×{x['height']} mm({x['from']} の外形、高さは {x['height_from']})",
                  file=sys.stderr)
        if skipped:
            print("  箱にしない（胴体の無い部品）: " + "、".join(f"{x['ref']} {x['label']}" for x in skipped), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
