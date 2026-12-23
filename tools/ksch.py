#!/usr/bin/env python3
"""
kicad-plus sch: 画面なしで回路図を直す(元の回路図の形式の版のまま保存)

  kicad-plus sch <入力.kicad_sch> [出力.kicad_sch|-] <手順ファイル|-> [--instructions 指示書.md]
      出力を省くと上書き（前の版は控える）。- にすると保存せず、確認だけ(接続の変化と ERC を表示)

手順(1 行 1 命令。# 以降は注釈。値に空白があれば "..." で囲む):
  info R28                                 部品の値・欄・端子(位置とネット)。Device:LED のように書けば、置く前の記号の端子
  set R1,R2,R5 Value 4.7kΩ                 欄を変える(部品は , 区切り / R* のような指定 / R1-R5 の範囲)
  set R* Tolerance ±1%                     無い欄は追加(隠す)
  set H1-H4 --exclude-from-bom             属性(--include-in-bom・--exclude-from-board・--dnp・--no-dnp など。下に一覧)
  rename R12 R40                           部品番号を変える
  symbol C2,C4 Device:C_Polarized          記号を差し替える(端子の番号と位置が同じものだけ)
  delete J2 1=+24V 2=GND 3=GND 4=+12V
                                           部品を消し、つながっていた配線の端にラベルを置く(ネットを保つ)
                                           ラベル名を省くと元のネット名(/+12V → +12V)。自動名のネットは名前の指定が要る
  move C8 to 63.5,177.8                    部品を動かす(接続は変えない)。その部品だけに付いた線・ラベル・電源記号は一緒に
  move R14,D9 by 10.16,0 [2=GND ...]       動き、ほかの部品への線は直角のまま伸び縮みする。ほかの物に触れて伸ばせない線は、
                                           切って両側をラベルでつなぐ(自動名のネットは、端子=名前 の指定が要る)
  insert R28 1kΩ Device:R at A1.20 footprint=... MPN=... Tolerance=±1%
                                           A1.20 から出ている配線を切って、途中に部品を直列に入れる
                                           (gap=2.54 で端子から離す距離。配線が短いと失敗する)
  insert R32 470Ω Device:R on 50.80,60.96 ...   配線の途中の点を中心に直列に入れる
  add U2 "L7805" Regulator_Linear:L7805 at 76.20,50.80 1=+12V 2=GND 3=+5V footprint=... MPN=...
                                           新しい部品を置き、端子ごとに短い線とラベルを付ける(rot=90 で回転)
  add R? 10kΩ Device:R at 76.2,50.8 ...     「?」で終わる番号は、空いている番号になる（insert でも。#PWR? も）
  add "#FLG03" PWR_FLAG power:PWR_FLAG at 20.32,30.48 1=+24V
                                           電源記号(部品番号が # で始まる)は部品表に入れない
  label +3V3 at A1.17                      端子に短い線とラベルを付ける
  noconnect J1.A6,J1.B6,A1.D1/TX          使わない端子に未接続の印(×)を付ける(端子は番号か名前。印がもう
                                           ある端子と、線・ラベル・ほかの端子がつながる端子は飛ばす)
  tidy                                     どの端子にもつながらなくなったラベルと線を消す(部品を消した
                                           あとの残り。名前を付け替えているラベルの組は残す)
  text "注記の文" at 45.72,198.12          注記
  title rev="B" date=2026-09-25            表題欄(title / date / rev / company)

手順ファイルなしで 1 つだけ（既定は上書き。前の版は <フォルダ>/.kicad-plus/backup/ に控え、kicad-plus undo <回路図> で戻せる）:
  kicad-plus sch noconnect <回路図> A1.1,A1.D1/TX,...   未接続の印を端子の接続点に（端子は番号か名前。何度流しても同じ）
  kicad-plus sch set <回路図> H1,H2,H3,H4 --exclude-from-bom
                                           属性: --exclude-from-bom / --include-in-bom、--exclude-from-board /
                                           --include-on-board、--dnp / --no-dnp、--exclude-from-sim / --include-in-sim、
                                           --exclude-from-pos-files / --include-in-pos-files（--no-exclude-from-… も）
  kicad-plus sch set <回路図> R1,R2 Value 4.7kΩ   欄
  kicad-plus sch tidy <回路図>                 どの端子にもつながらないラベルと線を消す
  kicad-plus sch info <回路図> A1              部品の値・欄・端子（Device:LED なら、置く前の記号の端子）
  （-o 出力 で別の名前に、--json で結果を機械が読む形に、--no-check で ERC などを省く）
  取付穴（H1〜H4）の footprint_symbol_mismatch「Exclude from bill of materials」は、記号を --exclude-from-bom に
  してから kicad-plus pcb update-from-schematic --in-place <基板> で直る（--exclude-from-board は使わない。
  基板から除くと取付穴が「回路図に無い部品」になる）

階層のシートの中を直すときは --root <一番上の回路図>（部品番号・ネット名・接続の差を、設計全体で見る）。

保存後に必ず: 元の回路図との「接続の差」「部品表の差」と ERC の結果を表示する(意図どおりか確かめる)。
基板への反映(部品の追加・形状の変更)は kicad-plus pcbsync（KiCad の画面の「回路図から基板を更新」と同じ）で行う。
"""
import argparse, contextlib, copy, difflib, fnmatch, json, math, os, re, shlex, shutil, subprocess, sys, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))   # Windows の埋め込み用の Python は、このフォルダを探さない
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import oserr

import kwork  # noqa: E402
import schnet  # noqa: E402
import sx  # noqa: E402
from sx import Q  # noqa: E402

SYMLIB = Path("/usr/share/kicad/symbols")
GRID = 1.27
_LIBS = {}


class Library(dict):
    """{名前: S 式}。使う記号だけを読み解く"""

    def __getitem__(self, name):
        s = super().__getitem__(name)
        if isinstance(s, str):
            self[name] = s = sx.parse(s)
        return s


def library(lib):
    """記号ライブラリの中身 {名前: S 式}。場所は、KiCad のライブラリの一覧（KICAD_PLUS_SYMBOL_LIBS が指す JSON
    {名前: 道筋}。画面の AI が渡す）か、標準の置き場。1 つのファイルでも、記号ごとに分けたフォルダでもよい"""
    if lib not in _LIBS:
        table = os.environ.get("KICAD_PLUS_SYMBOL_LIBS")
        where = json.loads(Path(table).read_text(encoding="utf-8")).get(lib) if table else None
        f = Path(where) if where else SYMLIB / f"{lib}.kicad_sym"
        if not f.exists():
            raise SystemExit(f"記号ライブラリが無い: {f}")
        files = sorted(f.glob("*.kicad_sym")) if f.is_dir() else [f]
        _LIBS[lib] = Library({n: s for p in files for n, s in sx.split_symbols(p.read_text(encoding="utf-8")).items()})
    return _LIBS[lib]


def sheet_trees(root):
    """設計の全部のシート [(道筋, S 式)]"""
    out, todo = {}, [Path(root).resolve()]
    while todo:
        path = todo.pop()
        if path in out or not path.is_file():
            continue
        out[path] = sx.read(path)
        for s in sx.find(out[path], "sheet"):
            f = sx.prop(s, "Sheetfile") or sx.prop(s, "Sheet file")
            if f:
                todo.append((path.parent / str(f[2])).resolve())
    return list(out.items())


def references(root):
    """設計の全部のシートにある部品番号（電源記号の #PWR01 なども）"""
    out = set()
    for _, tree in sheet_trees(root):
        for s in sx.find(tree, "symbol"):
            out.add(str(sx.prop(s, "Reference")[2]))
            for project in sx.find(sx.one(s, "instances") or [], "project"):
                out |= {str(sx.one(p, "reference")[1]) for p in sx.find(project, "path")}
    return out


def trial_copy(root):
    """設計の写しを一時フォルダに作り、シートの道筋 → 写しの道筋 を返す（下の階層のシートも無いと、そこの部品が消えて見える）"""
    root = Path(root).resolve()
    base = kwork.scratch() / "a" / "b" / "c" / "d"   # プロジェクトの外（../）のシートも一時フォルダの中に収まる深さ
    where = {}
    for path, _ in sheet_trees(root):
        where[path] = Path(os.path.normpath(base / os.path.relpath(path, root.parent)))
        where[path].parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, where[path])
    project = root.with_suffix(".kicad_pro")   # ERC の重さの設定
    if project.is_file():
        shutil.copyfile(project, base / project.name)
    return where


def placements(root, sheet):
    """階層の中で、そのシートが置かれている場所: [(KiCad の道筋 "/uuid/uuid…", ネット名の頭 "/親/子/")]。
    root から届かなければ、そのシート自身が一番上"""
    sheet = Path(sheet).resolve()
    out = []

    def walk(path, ids, name, above):
        tree = sx.read(path)
        if path == sheet:
            out.append((ids, name))
        for s in sx.find(tree, "sheet"):
            f, n = sx.prop(s, "Sheetfile") or sx.prop(s, "Sheet file"), sx.prop(s, "Sheetname") or sx.prop(s, "Sheet name")
            child = (path.parent / str(f[2])).resolve() if f else None
            if child and child.is_file() and child not in above:   # 自分を含むシートは KiCad も開けない
                walk(child, f"{ids}/{sx.one(s, 'uuid')[1]}", f"{name}{n[2] if n else ''}/", above | {child})

    root = Path(root).resolve()
    walk(root, "/" + str(sx.one(sx.read(root), "uuid")[1]), "/", {root})
    return out or [("/" + str(sx.one(sx.read(sheet), "uuid")[1]), "/")]


def fail(msg, rc=2):
    sys.stderr.write(msg + "\n")
    sys.exit(rc)


def number_words(e):
    """Python の英語の文（could not convert string to float: 'x'）を日本語に"""
    m = re.match(r"(?:could not convert string to float|invalid literal for int\(\) with base 10): (.*)", str(e))
    return f"数でない: {m.group(1)}" if m else "値の数か、「名前=値」の形" if "unpack" in str(e) or "dictionary" in str(e) else str(e)


def strip_comment(line):
    """手順の 1 行から注釈（空白のあとの # から行末）を取る。引用符の中の # は値（"abs #3"）、
    命令のすぐあとの # は電源記号の番号（add #PWR? …）"""
    m = re.match(r"\s*(?:add|set|rename|delete|move|info)\s+#", line)
    q, i = None, m.end() if m else 0
    while i < len(line):
        c = line[i]
        if c == "\\" and q != "'":
            i += 1
        elif q:
            q = None if c == q else q
        elif c in "\"'":
            q = c
        elif c == "#" and (i == 0 or line[i - 1].isspace()):
            return line[:i].strip()
        i += 1
    return line.strip()


def U():
    return Q(str(uuid.uuid4()))


def r3(v):
    return round(float(v) + 0.0, 3)


def num(v):
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def eff(hide=False, justify=None):
    e = ["effects", ["font", ["size", "1.27", "1.27"]]]
    if justify:
        e.append(["justify"] + justify)
    if hide:
        e.append(["hide", "yes"])
    return e


class Sch:
    def __init__(self, path, root=None):
        """root はこのシートを含む一番上の回路図。省くと、このシートが一番上"""
        self.path = Path(path)
        # 変えた所だけ書き換える(全体を書き直すと値 1 つで数千行の差分になり、CRLF も LF になった)
        try:
            self.root, self.keep = sx.read_keep(self.path)
            if self.root[0] != "kicad_sch":
                raise ValueError("KiCad の回路図の形式（(kicad_sch で始まる S 式）ではない")
            self.uuid = sx.one(self.root, "uuid")[1]
        except (OSError, ValueError, IndexError, TypeError) as e:
            why = oserr.why(e) if isinstance(e, OSError) else str(e) if isinstance(e, ValueError) else "中身が途中で切れているか、書き間違いがある"
            fail(f"回路図を読めない: {path}（{why}）")
        self.project = Path(root or path).stem
        self.places = placements(root, path) if root else [("/" + self.uuid, "/")]
        self.others = set()   # ほかのシートにある部品番号
        self.notes = []       # 直したあとに気をつけること
        self.clashes = []     # ほかの物に重なるか触れる所に置いた部品
        self.log = []      # 指示書(画面で同じことをする手順)
        self.new_syms = [] # 新しく置いた記号(最後に文字の置き場所を決める)
        self.result = {}   # 直接の形（sch noconnect・sch set）の結果

    # ---------------------------------------------------------------- 参照
    def symbols(self):
        return [s for s in sx.find(self.root, "symbol")]

    def ref(self, s):
        """部品番号。シートの中では、置いた場所ごとの番号（instances）が本物で、欄はその写し"""
        for project in sx.find(sx.one(s, "instances") or [], "project"):
            for p in sx.find(project, "path"):
                if p[1] == self.places[0][0]:
                    return sx.one(p, "reference")[1]
        return sx.prop(s, "Reference")[2]

    def sym(self, ref):
        for s in self.symbols():
            if self.ref(s) == ref:
                return s
        raise SystemExit(f"部品 {ref} が無い")

    def units(self, ref):
        """その部品番号の記号を全部（複数単位の部品は単位ごとに 1 つずつある）"""
        out = [s for s in self.symbols() if self.ref(s) == ref]
        if not out:
            raise SystemExit(f"部品 {ref} が無い")
        return out

    def select(self, spec):
        """'R1,R2' 'R*' 'R1-R5' → 部品のリスト(電源記号 #... は * では選ばない)"""
        out = []
        refs = [self.ref(s) for s in self.symbols()]
        for part in spec.split(","):
            m = re.match(r'^([A-Za-z_]+)(\d+)-(?:[A-Za-z_]+)?(\d+)$', part)
            if m:
                pre, a, b = m.group(1), int(m.group(2)), int(m.group(3))
                hit = [r for r in refs if re.fullmatch(rf'{pre}(\d+)', r) and a <= int(r[len(pre):]) <= b]
            elif any(c in part for c in "*?["):
                hit = [r for r in refs if fnmatch.fnmatchcase(r, part) and not r.startswith("#")]
            else:
                hit = [part] if part in refs else []
            if not hit:
                raise SystemExit(f"部品が見つからない: {part}")
            out += [r for r in hit if r not in out]
        return sorted(out, key=lambda r: (re.sub(r'[0-9]', '', r), int(re.sub(r'[^0-9]', '', r) or 0)))

    def libsym(self, lib_id):
        for s in sx.find(sx.one(self.root, "lib_symbols"), "symbol"):
            if s[1] == lib_id:
                return s
        return None

    def ensure_lib(self, lib_id):
        """回路図の中の記号の写しに無ければ、KiCad のライブラリから持ってくる"""
        if self.libsym(lib_id):
            return self.libsym(lib_id)
        if ":" not in lib_id:
            raise SystemExit(f"記号は ライブラリ:名前 で書く: {lib_id}")
        lib, name = lib_id.split(":", 1)
        S = library(lib)
        if name not in S:
            raise SystemExit(f"{lib} に記号 {name} が無い")
        s = copy.deepcopy(S[name])
        ext = sx.one(s, "extends")
        if ext:   # 派生の記号: 元の図形・端子に、派生側の欄をかぶせる
            base = copy.deepcopy(S[ext[1]])
            props = {p[1]: p for p in sx.find(s, "property")}
            body = [e for e in base if not (isinstance(e, list) and e and e[0] == "property")]
            newprops = [props.get(p[1], p) for p in sx.find(base, "property")]
            for k, p in props.items():
                if k not in [q[1] for q in newprops]:
                    newprops.append(p)
            subs = [e for e in body if isinstance(e, list) and e and e[0] == "symbol"]
            s = body[:2] + [e for e in body[2:] if not (isinstance(e, list) and e and e[0] == "symbol")] + newprops + subs
            for e in subs:
                e[1] = Q(e[1].replace(ext[1], name))
        s[1] = Q(lib_id)
        sx.one(self.root, "lib_symbols").append(s)
        return s

    def lib_pins(self, lib_id, unit=None, style=None):
        """記号の端子: [(番号, 名前, x, y, 向き)](記号の座標、y は上が正)。
        unit・style を渡すと、その単位（と共通の 0）・その表し方（と共通の 0）の端子だけ（複数単位の部品で、
        ほかの単位の端子をこの単位の位置で数えないように）"""
        pins = []

        def keep(sub):
            m = re.search(r'_(\d+)_(\d+)$', str(sub))
            if not m:
                return True
            u, st = int(m.group(1)), int(m.group(2))
            return (unit is None or u in (0, unit)) and (style is None or st in (0, style))

        def walk(x):
            for e in x:
                if isinstance(e, list):
                    if e and e[0] == "pin":
                        at = sx.one(e, "at")
                        nm = sx.one(e, "name")
                        pins.append((sx.one(e, "number")[1], nm[1] if nm else "", float(at[1]), float(at[2]),
                                     float(at[3]) if len(at) > 3 else 0.0))
                    elif e and e[0] == "symbol" and not keep(e[1]):
                        continue
                    else:
                        walk(e)
        walk(self.libsym(lib_id) or [])
        return pins

    @staticmethod
    def xform(at, mirror, px, py):
        x, y = float(at[1]), float(at[2])
        rot = int(float(at[3])) if len(at) > 3 else 0
        X, Y = px, -py
        r = math.radians(-rot)
        c, s = round(math.cos(r)), round(math.sin(r))
        X, Y = X * c - Y * s, X * s + Y * c
        if mirror:
            if mirror == "x":
                Y = -Y
            if mirror == "y":
                X = -X
        return r3(x + X), r3(y + Y)

    def pins(self, s):
        """配置済みの部品の端子: {番号: ((x, y), 外向き(dx, dy), 名前)}"""
        ln = sx.one(s, "lib_name")   # 回路図の中で記号を書き換えたとき、写しの名前は lib_name
        lib_id = ln[1] if ln else sx.one(s, "lib_id")[1]
        at = sx.one(s, "at")
        mir = sx.one(s, "mirror")
        mir = mir[1] if mir else None
        u, st = sx.one(s, "unit"), sx.one(s, "body_style") or sx.one(s, "convert")
        out = {}
        for n, name, px, py, ang in self.lib_pins(lib_id, int(u[1]) if u else None, int(st[1]) if st else None):
            p0 = self.xform(at, mir, px, py)
            a = math.radians(ang)
            p1 = self.xform(at, mir, px + round(math.cos(a)), py + round(math.sin(a)))
            out[n] = (p0, (r3(p0[0] - p1[0]), r3(p0[1] - p1[1])), name)   # 端子の先から本体と反対の向き
        return out

    def pinpos(self, pinref):
        """部品.端子（端子は番号か名前。D1/TX のような名前もそのまま）→ ((x, y), 外向き, 名前)"""
        return self.find_pin(pinref)[1]

    def find_pin(self, pinref):
        """部品.端子 → (端子の番号, ((x, y), 外向き, 名前))。番号を先に、無ければ名前で探す。
        名前が複数の端子に当たる（GND など）と誤り。複数単位の部品はどの単位の記号でも探す"""
        if "." not in pinref:
            raise SystemExit(f"端子の指定は 部品.端子（番号か名前）: {pinref}")
        ref, n = pinref.split(".", 1)   # 部品番号に「.」は無い。端子名には有りうる
        P = {}
        for s in self.symbols():
            if self.ref(s) == ref:
                for k, v in self.pins(s).items():
                    P.setdefault(k, v)
        if not P:
            raise SystemExit(f"部品 {ref} が無い")
        if n in P:
            return n, P[n]
        norm = lambda t: str(t).replace("{slash}", "/").strip()
        hit = [k for k, v in P.items() if norm(v[2]) == norm(n)] or \
              [k for k, v in P.items() if norm(v[2]).lower() == norm(n).lower()]
        if len(hit) == 1:
            return hit[0], P[hit[0]]
        if len(hit) > 1:
            raise SystemExit(f"{ref} の端子名 {n} は {len(hit)} 本ある（番号 {', '.join(hit)}）。番号で指定して")
        raise SystemExit(f"{ref} に端子 {n} が無い(端子: " + ", ".join(f"{k}={v[2]}" if v[2] and v[2] != k else k for k, v in P.items()) + ")")



    def wires(self):
        out = []
        for w in sx.find(self.root, "wire"):
            xy = sx.find(sx.one(w, "pts"), "xy")
            out.append(((r3(xy[0][1]), r3(xy[0][2])), (r3(xy[1][1]), r3(xy[1][2])), w))
        return out

    def wires_at(self, p):
        return [(a, b, w) for a, b, w in self.wires() if a == p or b == p]

    # ---------------------------------------------------------------- 追加
    def wire(self, a, b):
        self.root.append(["wire", ["pts", ["xy", num(a[0]), num(a[1])], ["xy", num(b[0]), num(b[1])]],
                          ["stroke", ["width", "0"], ["type", "default"]], ["uuid", U()]])

    def label(self, name, p, d):
        """p に向き d(外向き)のラベル"""
        ang = {(1, 0): 0, (-1, 0): 180, (0, -1): 90, (0, 1): 270}[(int(math.copysign(1, d[0])) if d[0] else 0,
                                                                    int(math.copysign(1, d[1])) if d[1] else 0)]
        j = "right" if ang in (180, 270) else "left"
        self.root.append(["label", Q(name), ["at", num(p[0]), num(p[1]), str(ang)], ["fields_autoplaced", "yes"],
                          eff(justify=[j, "bottom"]), ["uuid", U()]])

    def stub_label(self, name, p, d, length=2.54):
        q = (r3(p[0] + d[0] * length), r3(p[1] + d[1] * length))
        self.wire(p, q)
        self.label(name, q, d)
        return q

    def setprop(self, s, key, val, hide=True):
        p = sx.prop(s, key)
        if p:
            old = p[2]
            p[2] = Q(val)
            return old
        at = sx.one(s, "at")
        idx = max(i for i, e in enumerate(s) if isinstance(e, list) and e and e[0] == "property") + 1
        s.insert(idx, ["property", Q(key), Q(val), ["at", at[1], at[2], "0"], eff(hide=hide)])
        return None

    def lib_flag(self, lib_id, name):
        """記号の「部品表から除く」「基板から除く」（取付穴・ロゴなど）。書いてなければ yes"""
        e = sx.one(self.libsym(lib_id) or [], name)
        return e[1] if e and len(e) > 1 else "yes"

    def warn(self, what):
        self.notes.append(what)
        print(f"  注意: {what}")

    def number(self, ref):
        """R? → 設計の中で空いている番号（R12）。電源記号は #PWR01 のように 2 桁から"""
        if not ref.endswith("?"):
            return ref
        used = self.others | {self.ref(s) for s in self.symbols()}
        stem, n = ref[:-1], 1
        while (new := f"{stem}{n:02d}" if stem.startswith("#") else f"{stem}{n}") in used:
            n += 1
        return new

    def newsym(self, lib_id, ref, val, x, y, rot, fields):
        if ref in [self.ref(s) for s in self.symbols()] or ref in self.others:
            raise SystemExit(f"{ref} はもうある")
        if len(self.places) > 1:
            raise SystemExit(f"このシートは {len(self.places)} か所で使われているので、部品を足せない（場所ごとに別の番号が要る）。KiCad の画面で足す")
        self.ensure_lib(lib_id)
        pins = self.lib_pins(lib_id)
        lib = {p[1]: str(p[2]) for p in sx.find(self.libsym(lib_id), "property")}   # 記号が持っている既定(KiCad の画面で置くのと同じ)
        s = ["symbol", ["lib_id", Q(lib_id)], ["at", num(x), num(y), str(rot)], ["unit", "1"],
             ["exclude_from_sim", "no"], ["in_bom", self.lib_flag(lib_id, "in_bom")],
             ["on_board", self.lib_flag(lib_id, "on_board")], ["dnp", "no"], ["fields_autoplaced", "yes"],
             ["uuid", U()],
             ["property", Q("Reference"), Q(ref), ["at", num(x), num(y), "0"], eff()],
             ["property", Q("Value"), Q(val), ["at", num(x), num(y), "0"], eff()],
             ["property", Q("Footprint"), Q(fields.pop("footprint", fields.pop("Footprint", lib.get("Footprint", "")))), ["at", num(x), num(y), "0"], eff(hide=True)],
             ["property", Q("Datasheet"), Q(fields.pop("Datasheet", lib.get("Datasheet") or "~")), ["at", num(x), num(y), "0"], eff(hide=True)],
             ["property", Q("Description"), Q(fields.pop("Description", lib.get("Description", ""))), ["at", num(x), num(y), "0"], eff(hide=True)]]
        for k, v in fields.items():
            s.append(["property", Q(k), Q(v), ["at", num(x), num(y), "0"], eff(hide=True)])
        for n in dict.fromkeys(p[0] for p in pins):
            s.append(["pin", Q(n), ["uuid", U()]])
        s.append(["instances", ["project", Q(self.project), ["path", Q(self.places[0][0]), ["reference", Q(ref)], ["unit", "1"]]]])
        self.root.append(s)
        self.new_syms.append(s)
        if ref.startswith("#"):   # 電源記号(PWR_FLAG など): 部品表に入れず、部品番号は隠す
            sx.one(s, "in_bom")[1] = "no"
            sx.one(s, "on_board")[1] = "no"
            sx.prop(s, "Reference")[4] = eff(hide=True)
        return s

    # ---------------------------------------------------------------- 文字の置き場所(重ならない所を探す)
    @staticmethod
    def text_w(t, size=1.27):
        return sum(2.0 if ord(ch) > 0x2E80 else 1.0 for ch in t) * size * 0.82

    def body_rect(self, s):
        """記号の本体(図形と端子)を囲む四角 (x0, y0, x1, y1)"""
        lib_id = sx.one(s, "lib_id")[1]
        at = sx.one(s, "at")
        mir = sx.one(s, "mirror")
        mir = mir[1] if mir else None
        pts = []

        def walk(x):
            for e in x:
                if isinstance(e, list) and e:
                    if e[0] == "property":
                        continue
                    if e[0] in ("start", "end", "xy", "center", "mid") and len(e) >= 3:
                        try:
                            pts.append((float(e[1]), float(e[2])))
                        except ValueError:
                            pass
                    elif e[0] == "pin":
                        a = sx.one(e, "at")
                        ln = sx.one(e, "length")
                        px, py, ang = float(a[1]), float(a[2]), math.radians(float(a[3]) if len(a) > 3 else 0)
                        L = float(ln[1]) if ln else 0
                        pts.extend([(px, py), (px + L * round(math.cos(ang)), py + L * round(math.sin(ang)))])
                        continue
                    walk(e)
        walk(self.libsym(lib_id) or [])
        if not pts:
            x, y = float(at[1]), float(at[2])
            return (x - 1, y - 1, x + 1, y + 1)
        T = [self.xform(at, mir, px, py) for px, py in pts]
        return (min(p[0] for p in T), min(p[1] for p in T), max(p[0] for p in T), max(p[1] for p in T))

    def obstacles(self, skip=None):
        """重なってはいけない物の四角: 配線・ほかの記号の本体・ラベル・見えている文字"""
        R = []
        for a, b, _ in self.wires():
            R.append((min(a[0], b[0]) - 0.3, min(a[1], b[1]) - 0.3, max(a[0], b[0]) + 0.3, max(a[1], b[1]) + 0.3))
        for s in self.symbols():
            R.append(self.body_rect(s))
            if s is skip:
                continue
            for p in sx.find(s, "property"):
                e = sx.one(p, "effects")
                if not p[2] or (e and (["hide", "yes"] in e or "hide" in e)) or p[1] not in ("Reference", "Value"):
                    continue
                a = sx.one(p, "at")
                x, y, w = float(a[1]), float(a[2]), self.text_w(p[2])
                j = sx.one(e, "justify") if e else None
                x0 = x if j and "left" in j else x - w if j and "right" in j else x - w / 2
                R.append((x0, y - 0.8, x0 + w, y + 0.8))
        for lb in sx.find(self.root, "label") + sx.find(self.root, "global_label"):
            a = sx.one(lb, "at")
            x, y, ang, w = float(a[1]), float(a[2]), int(float(a[3])) if len(a) > 3 else 0, self.text_w(lb[1])
            R.append({0: (x, y - 1.5, x + w, y + 0.3), 180: (x - w, y - 1.5, x, y + 0.3),
                      90: (x - 1.5, y - w, x + 0.3, y), 270: (x - 1.5, y, x + 0.3, y + w)}.get(ang, (x, y - 1.5, x + w, y)))
        for tx in sx.find(self.root, "text"):
            a = sx.one(tx, "at")
            lines = tx[1].split("\n")
            w = max(self.text_w(l) for l in lines)
            R.append((float(a[1]), float(a[2]) - 1.6 * len(lines), float(a[1]) + w, float(a[2]) + 0.3))
        return R

    @staticmethod
    def hit(r, R):
        return any(not (r[2] <= o[0] or o[2] <= r[0] or r[3] <= o[1] or o[3] <= r[1]) for o in R)

    def place_fields(self, s):
        """部品番号と値を、配線・部品・ほかの文字に重ならない所に置く(本体の右→上→下→左の順に、近い所から)"""
        at = sx.one(s, "at")
        rot = at[3] if len(at) > 3 else "0"
        fang = "90" if rot in ("90", "270") else "0"   # 欄の角度は記号の回転と組み合わさる → 横書きになるように
        texts = [sx.prop(s, k)[2] for k in ("Reference", "Value")]
        w = max(self.text_w(t) for t in texts)
        h = 2.54 + 1.6            # 2 行
        b = self.body_rect(s)
        R = self.obstacles(skip=s)
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        cands = []
        wide = (b[2] - b[0]) > (b[3] - b[1])   # 横長(DCDC など)は上から、縦長(抵抗・コンデンサ)は右から
        for k in range(0, 8):
            d = 1.27 * k
            right, left = (b[2] + 0.8 + w / 2 + d, cy), (b[0] - 0.8 - w / 2 - d, cy)
            up, down = (cx, b[1] - 0.6 - h / 2 - d), (cx, b[3] + 0.6 + h / 2 + d)
            cands += [up, down, right, left] if wide else [right, up, down, left]
            for dy in (-2.54, 2.54, -5.08, 5.08):
                cands += [(b[2] + 0.8 + w / 2 + d, cy + dy), (b[0] - 0.8 - w / 2 - d, cy + dy)]
        best = None
        for gx, gy in cands:
            gx, gy = round(gx / 0.635) * 0.635, round(gy / 0.635) * 0.635
            r = (gx - w / 2, gy - h / 2, gx + w / 2, gy + h / 2)
            if not self.hit(r, R):
                best = (gx, gy)
                break
        if best is None:
            best = cands[0]
            self.warn(f"{texts[0]} の文字を重ならない所に置けなかった(右に置いた)")
        gx, gy = best
        for (px, py), key in zip([(gx, gy - 1.27), (gx, gy + 1.27)], ("Reference", "Value")):
            p = sx.prop(s, key)
            p[3] = ["at", num(px), num(py), fang]
            p[4] = eff()

    # ---------------------------------------------------------------- 命令
    def info(self, spec):
        """cmd_info と同じ中身を機械が読む形に（前は --json を受けておいて文字のままだった）"""
        return [{"ref": ref, "lib_id": str(sx.one(s, "lib_id")[1]), "at": [float(v) for v in sx.one(s, "at")[1:]],
                 "unit": int((sx.one(s, "unit") or [0, 1])[1]),
                 "fields": {str(p[1]): str(p[2]) for p in sx.find(s, "property") if p[2]},
                 "pins": [{"number": str(n), "name": str(name), "pos": list(pos), "wires": len(self.wires_at(pos)),
                           "net": self.netname.get((ref, n))} for n, (pos, d, name) in self.pins(s).items()]}
                for ref in self.select(spec) for s in self.units(ref)]

    def lib_info(self, lib_id):
        """置く前の記号の端子（番号・名前・記号の中の位置）"""
        self.ensure_lib(lib_id)
        s = self.libsym(lib_id)
        pick = lambda k: str((sx.prop(s, k) or [0, 0, ""])[2])   # noqa: E731
        kinds = {}

        def walk(x):
            for e in x:
                if isinstance(e, list):
                    if e and e[0] == "pin":
                        kinds[str(sx.one(e, "number")[1])] = PIN_KIND.get(str(e[1]), str(e[1]))
                    else:
                        walk(e)
        walk(s)
        pins = sorted(self.lib_pins(lib_id), key=lambda p: (len(str(p[0])), str(p[0])))
        return {"lib_id": lib_id, "description": pick("Description"), "footprint": pick("Footprint"),
                "pins": [{"number": str(n), "name": "" if name == "~" else str(name), "kind": kinds.get(str(n), ""), "pos": [x, 0.0 - y]}
                         for n, name, x, y, _ in pins]}

    def cmd_info(self, a):
        if ":" in a[0]:
            r = self.lib_info(a[0])
            print(f"{r['lib_id']}: {r['description'] or '（説明なし）'}" + (f"  既定のフットプリント {r['footprint']}" if r["footprint"] else ""))
            for p in r["pins"]:
                print(f"  端子 {p['number']}" + (f"({p['name']})" if p["name"] else "") + f"  {p['kind']}  中心から ({p['pos'][0]:g}, {p['pos'][1]:g})")
            return
        for ref, s in [(r, s) for r in self.select(a[0]) for s in self.units(r)]:
            print(f"{ref}: {sx.one(s, 'lib_id')[1]}  位置 {sx.one(s, 'at')[1:]}")
            for p in sx.find(s, "property"):
                if p[2]:
                    print(f"  {p[1]}: {p[2]}")
            for n, (pos, d, name) in self.pins(s).items():
                ws = len(self.wires_at(pos))
                print(f"  端子 {n}({name}) {pos} 配線 {ws} 本 ネット {self.netname.get((ref, n), '—')}")

    # 記号の属性（kicad_sch の (in_bom yes) など）: 指定の名前 → (トークン, その値で付く yes/no)
    ATTRS = {
        "--exclude-from-bom": ("in_bom", "no"), "--include-in-bom": ("in_bom", "yes"), "--no-exclude-from-bom": ("in_bom", "yes"),
        "--exclude-from-board": ("on_board", "no"), "--include-on-board": ("on_board", "yes"),
        "--no-exclude-from-board": ("on_board", "yes"),
        "--dnp": ("dnp", "yes"), "--no-dnp": ("dnp", "no"),
        "--exclude-from-sim": ("exclude_from_sim", "yes"), "--include-in-sim": ("exclude_from_sim", "no"),
        "--no-exclude-from-sim": ("exclude_from_sim", "no"),
        "--exclude-from-pos-files": ("in_pos_files", "no"), "--include-in-pos-files": ("in_pos_files", "yes"),
        "--no-exclude-from-pos-files": ("in_pos_files", "yes"),
    }
    ATTR_ORDER = ("unit", "body_style", "convert", "exclude_from_sim", "in_bom", "on_board", "in_pos_files", "dnp")
    ATTR_JA = {"in_bom": ("部品表に入れる", "部品表から除く"), "on_board": ("基板に置く", "基板から除く"),
               "dnp": ("実装しない(DNP)を外す", "実装しない(DNP)"), "exclude_from_sim": ("シミュレーションに入れる", "シミュレーションから除く"),
               "in_pos_files": ("実装位置ファイルに入れる", "実装位置ファイルから除く")}

    def set_attr(self, s, tok, val):
        """記号の属性 (tok yes|no) を val に。無ければ KiCad の並び順の所に足す。前の値を返す"""
        e = sx.one(s, tok)
        if e:
            old = e[1]
            e[1] = val
            return old
        idx = 0
        for i, x in enumerate(s):
            if isinstance(x, list) and x and x[0] in self.ATTR_ORDER and \
                    self.ATTR_ORDER.index(x[0]) < self.ATTR_ORDER.index(tok):
                idx = i + 1
        if not idx:
            idx = next(i for i, x in enumerate(s) if isinstance(x, list) and x and x[0] == "at") + 1
        s.insert(idx, [tok, val])
        return None

    def cmd_set(self, a):
        if len(a) >= 2 and all(x.startswith("--") for x in a[1:]):
            return self.set_attrs(self.select(a[0]), a[1:])
        refs, key, val = self.select(a[0]), a[1], a[2]
        if key == "Reference":   # 部品番号は欄だけでなく instances にもある（欄だけ変えても KiCad は元の番号に戻す）
            if len(refs) != 1:
                raise SystemExit(f"部品番号は 1 つずつ変える（{a[0]} は {len(refs)} 個に当たる）")
            return self.cmd_rename([refs[0], val])
        # KiCad が元から持つ欄の打ち間違い（Valeu）を、新しい欄として黙って足さない
        if key not in KNOWN_FIELDS and not any(sx.prop(s, key) for ref in refs for s in self.units(ref)):
            near = difflib.get_close_matches(key.lower(), [k.lower() for k in KNOWN_FIELDS], 1, 0.75)
            real = next((k for k in KNOWN_FIELDS if near and k.lower() == near[0]), None)
            if real:
                raise SystemExit(f"欄 {key} は {real} の打ち間違い？（別の欄を足すなら、もっと違う名前に）")
        olds = {}
        for ref in refs:
            old = [self.setprop(s, key, val, hide=key != "Value") for s in self.units(ref)][0]
            olds.setdefault(old or "", []).append(ref)
        for old, rs in olds.items():
            self.log.append(f"{schnet.refs_text(rs)} の「{key}」を {'「' + old + '」から' if old else '(新しい欄)'}「{val}」に変える"
                            + ("(「シンボル フィールド テーブル」で一括が楽)" if len(rs) > 3 else ""))
        print(f"set {','.join(sorted(refs, key=lambda r: (re.sub(r'[0-9]', '', r), int(re.sub(r'[^0-9]', '', r) or 0))))} {key} = {val}")

    def set_attrs(self, refs, flags):
        """set H1,H2 --exclude-from-bom --dnp ...: 記号の属性。複数単位の部品は全部の単位の記号に"""
        bad = [f for f in flags if f not in self.ATTRS]
        if bad:
            raise SystemExit(f"属性の指定が違う: {' '.join(bad)}（使えるもの: {' '.join(self.ATTRS)}）")
        changes = []
        for ref in refs:
            for s in [x for x in self.symbols() if self.ref(x) == ref]:
                for f in flags:
                    tok, val = self.ATTRS[f]
                    old = self.set_attr(s, tok, val)
                    if old != val:
                        changes.append((ref, tok, val))
        seen = []
        for ref, tok, val in changes:
            if (ref, tok, val) not in seen:
                seen.append((ref, tok, val))
        by = {}
        for ref, tok, val in seen:
            by.setdefault((tok, val), []).append(ref)
        for (tok, val), rs in by.items():
            ja = self.ATTR_JA[tok][1 if (val == "no") != (tok in ("dnp", "exclude_from_sim")) else 0]
            self.log.append(f"{schnet.refs_text(rs)} の属性を「{ja}」にする（記号のプロパティ → 属性）")
            print(f"set {','.join(rs)} {tok}={val}（{ja}）")
        if not seen:
            print(f"set {','.join(refs)}: 属性はもうその値（変えない）")
        self.result.setdefault("set", []).extend({"ref": r, "attribute": t, "value": v} for r, t, v in seen)

    def cmd_rename(self, a):
        syms = self.units(a[0])
        if a[1] == a[0]:
            print(f"rename {a[0]}: もうその番号（変えない）")
            return
        if a[1] in [self.ref(x) for x in self.symbols()] or a[1] in self.others:
            raise SystemExit(f"{a[1]} はもうある")
        for s in syms:
            inst = list(self._walk(s, "reference"))
            # 2 回以上使うシートでは、置いた所ごとに別の番号が並ぶ。その番号の所だけ変える（全部変えると番号が重なる）
            mine = [r for r in inst if r[1] == a[0]] or (inst if len({str(r[1]) for r in inst}) == 1 else [])
            if inst and not mine:
                raise SystemExit(f"{a[0]} の番号がシートの置き場所ごとに違う（{', '.join(sorted({str(r[1]) for r in inst}))}）。KiCad の画面で変える")
            for r in mine:
                r[1] = Q(a[1])
            sx.prop(s, "Reference")[2] = Q(a[1])
        self.log.append(f"{a[0]} の部品番号を {a[1]} に変える")
        print(f"rename {a[0]} → {a[1]}")

    def _walk(self, x, name):
        for e in x:
            if isinstance(e, list):
                if e and e[0] == name:
                    yield e
                yield from self._walk(e, name)

    def cmd_symbol(self, a):
        lib_id = a[1]
        self.ensure_lib(lib_id)
        for ref, s in [(r, s) for r in self.select(a[0]) for s in self.units(r)]:
            before = {n: p[0] for n, p in self.pins(s).items()}
            old = sx.one(s, "lib_id")[1]
            sx.one(s, "lib_id")[1] = Q(lib_id)
            ln = sx.one(s, "lib_name")
            if ln:   # 回路図の中で書き換えた記号の名前。残すと KiCad は元の記号のまま使う
                s.remove(ln)
            after = {n: p[0] for n, p in self.pins(s).items()}
            if before != after:
                sx.one(s, "lib_id")[1] = Q(old)
                raise SystemExit(f"{ref}: {old} と {lib_id} で端子の番号か位置が違うので差し替えられない\n  前 {before}\n  後 {after}")
            self.log.append(f"{ref} の記号を {old} から {lib_id} に差し替える(「記号を変更」)")
        print(f"symbol {a[0]} → {lib_id}")

    def cmd_delete(self, a):
        ref = a[0]
        names = dict(x.split("=", 1) for x in a[1:])
        syms = self.units(ref)
        placed = []
        for n, (pos, d, pname) in [kv for s in syms for kv in self.pins(s).items()]:
            if n in [x.split("→")[0] for x in placed]:
                continue   # どの単位にもある共通の端子
            if not self.wires_at(pos):
                continue   # 何もつながっていない端子
            name = names.get(n) or self.local_name(ref, n, f"delete {ref}")
            self.label(name, pos, self._wire_dir(pos, d))
            placed.append(f"{n}→{name}")
        for s in syms:
            self.root.remove(s)
        self.log.append(f"{ref} を削除し、つながっていた配線の端にラベルを置く({', '.join(placed)})")
        print(f"delete {ref}(ラベル {', '.join(placed) or 'なし'})")
        left = self.islands()
        if left:
            self.warn(f"どの端子にもつながらない線・ラベルが {len(left)} か所ある"
                      f"（{'、'.join(n or '名前なし' for n, _ in left[:6])}）。tidy で消せる")

    def local_name(self, ref, n, command):
        """このシートのラベルで、端子 n のネットを言い表す名前"""
        net, prefix = self.netname.get((ref, n), ""), self.places[0][1]
        if net.startswith(prefix):
            return net[len(prefix):]
        if net and not net.startswith(("/", "Net-(", "unconnected")):
            return net
        raise SystemExit(f"{ref}.{n} のネット名が自動の名前({net})。{command} {n}=名前 のように指定して")

    LABELS = ("label", "global_label", "hierarchical_label")

    def islands(self):
        """どの端子にもつながらない線・ラベルのかたまり: [(名前, 要素の並び)]。バス・シートの端子・階層ラベルに触れるものと、
        名前が 2 つ以上あるもの(ネットの名前を付け替えている)は、消すとつながりが変わるので入れない"""
        at = lambda e: (r3(sx.one(e, "at")[1]), r3(sx.one(e, "at")[2]))
        near = lambda p, q: abs(p[0] - q[0]) < 0.005 and abs(p[1] - q[1]) < 0.005

        on = self.on_wire

        items = [("wire", a, b, w) for a, b, w in self.wires()]
        for k in self.LABELS + ("junction", "no_connect"):
            items += [(k, at(e), at(e), e) for e in sx.find(self.root, k)]
        keep = [pos for s in self.symbols() for pos, _, _ in self.pins(s).values()]
        for sheet in sx.find(self.root, "sheet"):
            keep += [at(p) for p in sx.find(sheet, "pin")]
        for e in sx.find(self.root, "bus_entry"):
            p, size = at(e), sx.one(e, "size")
            keep += [p, (r3(p[0] + float(size[1])), r3(p[1] + float(size[2])))]
        for e in sx.find(self.root, "bus"):
            keep += [(r3(q[1]), r3(q[2])) for q in sx.find(sx.one(e, "pts"), "xy")]
        parent = list(range(len(items)))

        def top(i):
            while parent[i] != i:
                parent[i] = i = parent[parent[i]]
            return i

        for i, (ki, a, b, _) in enumerate(items):
            for j in range(i):
                kj, c, d, _ = items[j]
                if on(a, c, d) or on(b, c, d) or on(c, a, b) or on(d, a, b):
                    parent[top(i)] = top(j)
        groups = {}
        for i, it in enumerate(items):
            groups.setdefault(top(i), []).append(it)
        out = []
        for g in groups.values():
            names = {str(e[1]) for k, _, _, e in g if k in self.LABELS}
            kinds = {k for k, _, _, _ in g}
            if len(names) > 1 or "hierarchical_label" in kinds or not kinds & {"wire", *self.LABELS}:
                continue
            if any(on(p, a, b) if k == "wire" else near(p, a) for p in keep for k, a, b, _ in g):
                continue
            out.append((next(iter(names), ""), [e for _, _, _, e in g]))
        return out

    def cmd_tidy(self, a):
        """tidy: どの端子にもつながらない線・ラベルを消す"""
        if a:
            raise SystemExit("tidy に引数は無い")
        left = self.islands()
        gone = {id(e) for _, g in left for e in g}
        self.root[:] = [e for e in self.root if id(e) not in gone]
        names = "、".join(sorted({n for n, _ in left if n})) or "名前なし"
        if left:
            self.log.append(f"どの端子にもつながらない線・ラベルを消す（{names}）")
            print(f"tidy: どの端子にもつながらない線・ラベルを {len(left)} か所消した（{names}）")
        else:
            print("tidy: 消すものは無い")
        self.result["tidy"] = [n for n, _ in left]

    def _wire_dir(self, pos, d):
        """配線の端に置くラベルの向き: 配線と反対(部品のあった側)"""
        ws = self.wires_at(pos)
        a, b, _ = ws[0]
        o = b if a == pos else a
        v = (o[0] - pos[0], o[1] - pos[1])
        return (-(v[0] > 0) + (v[0] < 0), -(v[1] > 0) + (v[1] < 0))

    def stretch(self, P, Qp, w, d, length):
        """P から出て Qp のラベルで終わる線を、ラベルごと length まで延ばす。先が空いていなければ None"""
        labels = [x for k in ("label", "global_label", "hierarchical_label") for x in sx.find(self.root, k)
                  if (r3(sx.one(x, "at")[1]), r3(sx.one(x, "at")[2])) == Qp]
        if not labels or len(self.wires_at(Qp)) != 1:
            return None
        E = (r3(P[0] + d[0] * length), r3(P[1] + d[1] * length))
        x0, x1 = sorted((Qp[0], E[0]))
        y0, y1 = sorted((Qp[1], E[1]))
        within = lambda p: x0 <= p[0] <= x1 and y0 <= p[1] <= y1
        pins = [pos for s in self.symbols() for pos, _, _ in self.pins(s).values()]
        others = [(a, b) for a, b, o in self.wires() if o is not w]
        crossing = [1 for a, b in others if max(min(a[0], b[0]), x0) <= min(max(a[0], b[0]), x1)
                    and max(min(a[1], b[1]), y0) <= min(max(a[1], b[1]), y1)]
        bodies = [1 for s in self.symbols() for r in [self.body_rect(s)] if r[0] < x1 + 1 and r[2] > x0 - 1 and r[1] < y1 + 1 and r[3] > y0 - 1
                  and P not in [p for p, _, _ in self.pins(s).values()]]
        if any(within(p) for p in pins) or crossing or bodies:
            return None
        for x in labels:
            at = sx.one(x, "at")
            at[1], at[2] = num(E[0]), num(E[1])
        xy = sx.find(sx.one(w, "pts"), "xy")
        k = 0 if (r3(xy[0][1]), r3(xy[0][2])) == Qp else 1
        xy[k][1], xy[k][2] = num(E[0]), num(E[1])
        return E

    def cmd_insert(self, a):
        """insert 部品番号 値 記号 at 部品.端子 [gap=2.54] ... / insert ... on x,y(配線の途中の点を中心に)"""
        ref, val, lib_id, how = self.number(a[0]), a[1], a[2], a[3]
        if how not in ("at", "on"):
            raise SystemExit("insert 部品番号 値 記号 at 部品.端子 ... か、insert ... on x,y ...")
        opts = dict(x.split("=", 1) for x in a[5:])
        gap = float(opts.pop("gap", 2.54))
        self.ensure_lib(lib_id)
        if how == "at":
            P, _, _ = self.pinpos(a[4])
            ws = self.wires_at(P)
            if len(ws) != 1:
                raise SystemExit(f"{a[4]} から出ている配線が {len(ws)} 本(1 本のときだけ挿入できる)")
            wa, wb, w = ws[0]
            Qp = wb if wa == P else wa
            where = a[4]
        else:
            px, py = (r3(v) for v in a[4].split(","))
            hitw = [(wa, wb, w) for wa, wb, w in self.wires()
                    if (wa[0] == wb[0] == px and min(wa[1], wb[1]) < py < max(wa[1], wb[1])) or
                       (wa[1] == wb[1] == py and min(wa[0], wb[0]) < px < max(wa[0], wb[0]))]
            if len(hitw) != 1:
                raise SystemExit(f"({px}, {py}) を通る縦か横の配線が {len(hitw)} 本(1 本のときだけ)")
            P, Qp, w = hitw[0]
            where = f"({num(px)}, {num(py)}) の配線"
        L = abs(Qp[0] - P[0]) + abs(Qp[1] - P[1])
        d = (round((Qp[0] - P[0]) / L), round((Qp[1] - P[1]) / L))
        if abs(d[0]) + abs(d[1]) != 1:
            raise SystemExit(f"{where} が斜め")
        # 記号の向きを配線に合わせる(at のときは 1 番端子を指定の端子側に)
        for rot in (0, 90, 180, 270):
            tmp = ["symbol", ["lib_id", Q(lib_id)], ["at", "0", "0", str(rot)]]
            pp = self.pins(tmp)
            if len(pp) != 2:
                raise SystemExit(f"{lib_id} は端子が 2 つでない(直列に入れられるのは 2 端子の部品)")
            (n1, (p1, _, _)), (n2, (p2, _, _)) = sorted(pp.items())
            v = (p2[0] - p1[0], p2[1] - p1[1])
            span = abs(v[0]) + abs(v[1])
            if (round(v[0] / span), round(v[1] / span)) == d:
                break
        if how == "on":
            off = (abs(px - P[0]) + abs(py - P[1])) - span / 2   # 点が部品の中心
            if off < -1e-6 or off + span > L + 1e-6:
                raise SystemExit(f"{where}: 部品({span:.2f}mm)が配線からはみ出す")
            gap = off
        need = gap + span
        if L < need - 1e-6 and how == "at":   # add の短い線とラベルなら、ラベルごと先へ延ばす
            Qp = self.stretch(P, Qp, w, d, need + 2.54) or Qp
            L = abs(Qp[0] - P[0]) + abs(Qp[1] - P[1])
        if L < need - 1e-6:
            raise SystemExit(f"{where} の配線が短い({L:.2f}mm。部品に {span:.2f}mm＋端子から {gap:.2f}mm 要る。"
                             + ("gap=0 か on x,y も使える)" if gap else "先に部品の間を広げるか、delete と add で置き直す)"))
        a1 = (r3(P[0] + d[0] * gap), r3(P[1] + d[1] * gap))
        cx, cy = r3(a1[0] - p1[0]), r3(a1[1] - p1[1])
        a2 = (r3(cx + p2[0]), r3(cy + p2[1]))
        self.root.remove(w)
        if a1 != P:
            self.wire(P, a1)
        if a2 != Qp:
            self.wire(a2, Qp)
        self.newsym(lib_id, ref, val, cx, cy, rot, opts)
        self.log.append(f"{where}((" + f"{num(P[0])}, {num(P[1])})〜({num(Qp[0])}, {num(Qp[1])}))を切り、"
                        f"{ref}({lib_id}、{val})を中心 ({num(cx)}, {num(cy)})・{rot}° に置いて直列に入れる")
        print(f"insert {ref} {val} {how} {a[4]}: 中心 ({num(cx)}, {num(cy)}) {rot}°")

    def cmd_add(self, a):
        ref, val, lib_id = self.number(a[0]), a[1], a[2]
        if a[3] != "at":
            raise SystemExit("add 部品番号 値 記号 at x,y [rot=0] [端子=ネット ...] [欄=値 ...]")
        x, y = (float(v) for v in a[4].split(","))
        opts = dict(t.split("=", 1) for t in a[5:])
        rot = int(opts.pop("rot", 0))
        self.ensure_lib(lib_id)
        pinnums = {p[0] for p in self.lib_pins(lib_id)}
        nets = {k: opts.pop(k) for k in list(opts) if k in pinnums}
        # 端子の番号に見えるのに無いもの（黙って欄にすると、つないだつもりの線が無いまま進む）
        ghost = [k for k in opts if re.fullmatch(r"[A-Z]{0,2}\d+", k)]
        if ghost:
            raise SystemExit(f"{ref}({lib_id}) に端子 {'・'.join(ghost)} が無い（端子: {', '.join(sorted(pinnums, key=lambda k: (len(k), k)))}）")
        near = [k for k in opts if k not in ("footprint", "Footprint") and difflib.get_close_matches(k.lower(), ["footprint"], 1, 0.8)]
        if near:
            raise SystemExit(f"欄 {near[0]} は footprint の打ち間違い？（別の欄にするなら、置いたあとに set で）")
        given = "footprint" in opts or "Footprint" in opts
        around = self.surroundings()
        s = self.newsym(lib_id, ref, val, x, y, rot, opts)
        self.check_place(s, nets, around)
        fp = sx.prop(s, "Footprint")
        if fp is not None and str(fp[2]).strip() and not given:
            print(f"  {ref} のフットプリントは記号の既定: {fp[2]}（違えば footprint= で）")
        if not ref.startswith("#") and (fp is None or not str(fp[2]).strip()):
            self.warn(f"{ref} のフットプリントが空（基板に足せない。footprint=ライブラリ:名前 を付けるか、あとで set）")
        P = self.pins(s)
        for n, name in nets.items():
            pos, d, _ = P[n]
            self.stub_label(name, pos, d)
        self.log.append(f"{ref}({lib_id}、{val})を ({num(x)}, {num(y)})・{rot}° に置き、"
                        + "、".join(f"端子 {n} に短い線とラベル {v}" for n, v in nets.items()))
        print(f"add {ref} {val} at ({num(x)}, {num(y)})")

    @staticmethod
    def spot(e):
        at = sx.one(e, "at")
        return r3(at[1]), r3(at[2])

    def attached(self, syms, pos):
        """syms の端子の先 pos につながる物をたどる → (要素の並び, syms だけに付いているか)。
        線・ラベル・接続点・未接続の印・電源の記号だけでできていれば、部品と一緒に動かせる"""
        items = [([a, b], w) for a, b, w in self.wires()]
        items += [([self.spot(e)], e) for k in self.LABELS + ("junction", "no_connect") for e in sx.find(self.root, k)]
        others = []
        for o in self.symbols():
            if any(o is s for s in syms):
                continue
            ends = [p for p, _, _ in self.pins(o).values()]
            if self.ref(o).startswith("#"):
                items.append((ends, o))
            else:
                others += ends
        for sheet in sx.find(self.root, "sheet"):
            others += [self.spot(p) for p in sx.find(sheet, "pin")]
        for e in sx.find(self.root, "bus_entry"):
            p, size = self.spot(e), sx.one(e, "size")
            others += [p, (r3(p[0] + float(size[1])), r3(p[1] + float(size[2])))]

        def touch(p, ends, e):
            return self.on_wire(p, *ends) if e[0] == "wire" else any(math.dist(p, q) < 0.005 for q in ends)
        found, rest, reach = [], items, [([pos], ["pin"])]
        while reach:
            ends, e = reach.pop()
            near = [x for x in rest if any(touch(p, ends, e) for p in x[0]) or any(touch(p, *x) for p in ends)]
            rest = [x for x in rest if not any(x is y for y in near)]
            found += near
            reach += near
        alone = not any(touch(p, ends, e) for p in others for ends, e in [([pos], ["pin"])] + found)
        return [e for _, e in found], alone

    @staticmethod
    def shift(e, dx, dy):
        """要素を、欄の文字の位置ごとずらす"""
        for x in [e] + [x for x in e if isinstance(x, list) and x and x[0] == "property"] + sx.find(sx.one(e, "pts") or [], "xy"):
            v = x if x[0] == "xy" else sx.one(x, "at")
            if v:
                v[1:3] = [num(r3(float(v[1]) + dx)), num(r3(float(v[2]) + dy))]

    def cmd_move(self, a):
        """move 部品 to x,y | by dx,dy [端子=ネット ...]: 接続を変えずに動かす"""
        if len(a) < 3 or a[1] not in ("to", "by"):
            raise SystemExit("move 部品番号 to x,y（まとめてずらすなら move 部品,部品 by dx,dy）")
        refs, names = self.select(a[0]), dict(v.split("=", 1) for v in a[3:])
        syms = [s for ref in refs for s in self.units(ref)]
        split = [ref for ref in refs if len(self.units(ref)) != 1]
        if split:
            raise SystemExit(f"{'・'.join(split)} は記号がいくつかに分かれている部品なので、move では動かせない")
        if a[1] == "to" and len(syms) != 1:
            raise SystemExit("to で動かせるのは 1 つだけ。まとめてずらすなら move 部品,部品 by dx,dy")
        x, y = (float(v) for v in a[2].split(","))
        home = self.spot(syms[0])
        dx, dy = (r3(round(v / GRID) * GRID) for v in ((x - home[0], y - home[1]) if a[1] == "to" else (x, y)))
        who = "・".join(refs)
        if not dx and not dy:
            print(f"move {who}: もうその位置（動かさない）")
            return
        move = MOVE(self, syms)
        over, touch = move.trouble(dx, dy)

        def nearby():
            free = move.free(dx, dy)
            if not free or free == (dx, dy):
                return ""
            at = f"{num(r3(home[0] + free[0]))},{num(r3(home[1] + free[1]))}" if a[1] == "to" else f"by {num(free[0])},{num(free[1])}"
            return f"。近くの{'空いている所' if move.plan(*free)[1] else '、線を切らずに置ける所'}は {at}"
        if over or touch:
            self.warn(f"{who} の移動先は" + "、".join(([f"{'・'.join(over)} と重なっている"] if over else [])
                      + ([f"{'・'.join(touch)} がほかの線か端子に触れてつながっている"] if touch else [])) + nearby())
            self.clashes.append(refs[0])

        def name(ref, n):
            try:
                return names.get(n) or self.local_name(ref, n, " ".join(["move"] + a[:3]))
            except SystemExit as e:
                raise SystemExit(f"{ref}.{n} の線は伸ばすとほかの物に触れるので、切ってラベルでつなぐ。{e.code}{nearby()}")
        cut = move.apply(dx, dy, name)
        way = "・".join(f"{t}へ {num(abs(v))}" for v, t in ((dx, "右" if dx > 0 else "左"), (dy, "下" if dy > 0 else "上")) if v)
        what = (f"{who} を ({num(r3(home[0] + dx))}, {num(r3(home[1] + dy))}) に動かす" if a[1] == "to"
                else f"{who} を{way} mm ずらす")
        self.log.append(what + (f"（{'・'.join(f'{r}.{n}' for r, n, _ in cut)} の線は届かないので切り、ラベル "
                                f"{'・'.join(dict.fromkeys(c for _, _, c in cut))} でつなぐ）" if cut else "（つながっている線も付いてくる）"))
        print(f"move {who} {a[1]} {a[2]}" + (f"(ラベル {', '.join(f'{r}.{n}→{c}' for r, n, c in cut)})" if cut else ""))

    def cmd_label(self, a):
        name, pin = a[0], a[2]
        pos, d, _ = self.pinpos(pin)
        self.stub_label(name, pos, d)
        self.log.append(f"{pin} に短い線とラベル {name} を付ける")
        print(f"label {name} at {pin}")

    def cmd_noconnect(self, a):
        """noconnect J1.A6,J1.B6,A1.D1/TX: 使わない端子に「未接続」の印（× の印）を、端子の接続点に付ける。
        端子は番号か名前。印がもうある端子は飛ばす（何度流しても同じ）。線かほかの端子がつながっている端子も
        飛ばす（ほかの端子とつながる端子に × を付けると ERC の誤りになる）。ラベルでほかの端子とつながる端子も
        飛ばす（ネットリストで、そのネットの端子が 2 つ以上）。その端子だけのラベル（生成元が「つながない」とした
        ネット名など）は妨げない（× を付けると ERC の isolated_pin_label が消える）"""
        done, already, connected, dup = [], [], [], []
        seen = set()    # 同じ端子を番号と名前で 2 回指定されても 1 回に数える（前は「印がもうある」が 2 回出た）
        have = {(r3(at[1]), r3(at[2])) for at in (sx.one(x, "at") for x in sx.find(self.root, "no_connect")) if at}
        others = {}
        for s in self.symbols():
            for k, (pos, _, _) in self.pins(s).items():
                others.setdefault(pos, []).append((self.ref(s), k))
        for pin in [x for x in a[0].split(",") if x.strip()]:
            n, (pos, _, name) = self.find_pin(pin.strip())
            ref = pin.strip().split(".", 1)[0]
            shown = f"{ref}.{n}" + (f"({name})" if name and name != n else "")
            if (ref, n) in seen:
                if shown not in dup:
                    dup.append(shown)
                continue
            seen.add((ref, n))
            if pos in have:
                already.append(shown)
                continue
            net = getattr(self, "netname", {}).get((ref, n))
            shared = net and len({(r, q) for r, q, *_ in getattr(self, "netnodes", {}).get(net, [])}) > 1
            if self.wires_at(pos) or shared or [o for o in others.get(pos, []) if o != (ref, n)]:
                connected.append(shown)
                continue
            self.root.append(["no_connect", ["at", num(pos[0]), num(pos[1])], ["uuid", U()]])
            have.add(pos)
            done.append(shown)
        if dup:
            print(f"noconnect: 同じ端子を 2 回以上指定した（番号と名前など。1 回に数えた）: {', '.join(dup)}")
        if already:
            print(f"noconnect: 印がもうある（そのまま）: {', '.join(already)}")
        if connected:
            print(f"noconnect: 線かほかの端子とつながっているので付けない: {', '.join(connected)}")
        if done:
            self.log.append("、".join(done) + " に未接続の印（×）を付ける")
            print(f"noconnect {', '.join(done)}")
        self.result.setdefault("noconnect", {"added": [], "already": [], "connected": [], "duplicate": []})
        for k, v in (("added", done), ("already", already), ("connected", connected), ("duplicate", dup)):
            self.result["noconnect"][k] += v

    def cmd_text(self, a):
        x, y = (float(v) for v in a[2].split(","))
        self.root.append(["text", Q(a[0]), ["exclude_from_sim", "no"], ["at", num(x), num(y), "0"],
                          eff(justify=["left", "bottom"]), ["uuid", U()]])
        self.log.append(f"({num(x)}, {num(y)}) に注記「{a[0][:40]}…」")

    def cmd_title(self, a):
        tb = sx.one(self.root, "title_block")
        if not tb:
            idx = [i for i, e in enumerate(self.root) if isinstance(e, list) and e and e[0] == "paper"][0] + 1
            tb = ["title_block"]
            self.root.insert(idx, tb)
        for kv in a:
            k, v = kv.split("=", 1)
            if k not in ("title", "date", "rev", "company"):
                raise SystemExit(f"表題欄に {k} は無い（title・date・rev・company）")
            e = sx.one(tb, k)
            if e and str(e[1]) == v:
                print(f"title {k}: もう「{v}」（変えない）")
                self.notes.append(f"表題欄の {k} は、はじめから「{v}」。変えていない")
                continue
            if e:
                e[1] = Q(v)
            else:
                tb.append([k, Q(v)])
            self.log.append(f"表題欄の {k} を「{v}」に")

    @staticmethod
    def on_wire(p, a, b):
        """点 p が線 a-b の上（端も含む）か"""
        return (min(a[0], b[0]) - 0.005 <= p[0] <= max(a[0], b[0]) + 0.005 and min(a[1], b[1]) - 0.005 <= p[1] <= max(a[1], b[1]) + 0.005
                and abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) < 0.005 * max(1.0, math.dist(a, b)))

    def surroundings(self):
        """新しい部品を置く前の様子: (本体の四角と部品番号, 線, つながる点)"""
        wires = [(a, b) for a, b, _ in self.wires()]
        points = [pos for s in self.symbols() for pos, _, _ in self.pins(s).values()]
        points += [(r3(sx.one(e, "at")[1]), r3(sx.one(e, "at")[2])) for k in self.LABELS for e in sx.find(self.root, k)]
        for sheet in sx.find(self.root, "sheet"):
            points += [(r3(sx.one(p, "at")[1]), r3(sx.one(p, "at")[2])) for p in sx.find(sheet, "pin")]
        return [(self.body_rect(s), self.ref(s)) for s in self.symbols()], wires, points

    def clash(self, s, stubs, around):
        """そこに置くと困ること: (重なる物, 触れてつながってしまう端子)。stubs は短い線を付ける端子の番号"""
        bodies, wires, points = around
        x0, y0, x1, y1 = self.body_rect(s)
        over = [ref for r, ref in bodies if r[0] < x1 - 0.1 and r[2] > x0 + 0.1 and r[1] < y1 - 0.1 and r[3] > y0 + 0.1]
        if any(max(min(a[0], b[0]), x0 + 0.1) < min(max(a[0], b[0]), x1 - 0.1) + 0.001
               and max(min(a[1], b[1]), y0 + 0.1) < min(max(a[1], b[1]), y1 - 0.1) + 0.001 for a, b in wires):
            over.append("線")
        touch = []
        for n, (p, d, _) in self.pins(s).items():
            q = (r3(p[0] + d[0] * 2.54), r3(p[1] + d[1] * 2.54)) if n in stubs else p
            if any(self.on_wire(e, a, b) for a, b in wires for e in (p, q)) or \
               any(self.on_wire(e, p, q) for e in points + [e for w in wires for e in w]):
                touch.append(n)
        return over, touch

    def free_place(self, s, stubs, around):
        """近くで、何にも重ならず触れない位置（格子の上。見つからなければ None）"""
        at = sx.one(s, "at")
        x, y = float(at[1]), float(at[2])
        x, y = round(x / GRID) * GRID, round(y / GRID) * GRID
        trial = copy.deepcopy(s)
        spots = sorted(((i * 2.54, j * 2.54) for i in range(-24, 25) for j in range(-24, 25)), key=lambda v: math.hypot(*v))
        for dx, dy in spots:
            sx.one(trial, "at")[1:3] = [num(r3(x + dx)), num(r3(y + dy))]
            r = self.body_rect(trial)
            if min(r[:2]) > 15 and self.clash(trial, stubs, around) == ([], []):
                return r3(x + dx), r3(y + dy)
        return None

    def check_place(self, s, stubs, around):
        over, touch = self.clash(s, stubs, around)
        if not over and not touch:
            return
        where = self.free_place(s, stubs, around)
        ref = self.ref(s)
        what = ([f"{'・'.join(over)} と重なっている"] if over else []) + \
               ([f"端子 {'・'.join(touch)} が、ほかの線か端子に触れてつながっている"] if touch else [])
        self.warn(f"{ref} は{'、'.join(what)}" + (f"。近くの空いている所は {num(where[0])},{num(where[1])}" if where else ""))
        self.clashes.append(ref)

    def finish(self):
        for s in self.new_syms:
            if not self.ref(s).startswith("#"):
                self.place_fields(s)

    def save(self, out):
        try:
            Path(out).resolve().parent.mkdir(parents=True, exist_ok=True)
            sx.write_keep(out, self.root, self.keep)
        except OSError as e:
            fail(f"回路図を書けなかった: {out}（{oserr.why(e)}）", 4)


class MOVE:
    """部品をずらすときの、つながっている物の扱い。どこまでずらすか（ox, oy）を変えて、何度でも試せる。
    - その部品だけに付いた線・ラベル・電源の記号: 一緒に動く
    - ほかの部品へ行く線: 直角のまま伸び縮みさせる。ほかの物に触れるなら、切って両側をラベルでつなぐ"""

    def __init__(self, sch, syms):
        self.sch, self.syms, self.along, self.links = sch, syms, [], []
        for s in syms:
            for n, (pos, d, _) in sch.pins(s).items():
                found, alone = sch.attached(syms, pos)
                if alone:
                    self.along += [e for e in found if not any(e is k for k in self.along)]
                    continue
                if not any(e[0] == "wire" for e in found):
                    raise SystemExit(f"{sch.ref(s)}.{n} は、線を通さずにほかの部品の端子に直接付いているので、動かすと離れる")
                here = [e for e in found if (sch.on_wire(pos, *self.ends(e)) if e[0] == "wire" else e[0] != "symbol" and sch.spot(e) == pos)
                        or (e[0] == "symbol" and pos in [p for p, _, _ in sch.pins(e).values()])]
                only = here[0] if len(here) == 1 and here[0][0] == "wire" and pos in self.ends(here[0]) else None
                self.links.append((s, n, pos, d, only))
        mine = syms + self.along
        self.wires = [w for _, _, _, _, w in self.links if w is not None]
        rest = copy.copy(sch.root)
        sch.root[:] = [e for e in rest if not any(e is m for m in mine + self.wires)]
        self.bodies, self.fixed, self.points = sch.surroundings()
        sch.root[:] = rest

    @staticmethod
    def ends(w):
        xy = sx.find(sx.one(w, "pts"), "xy")
        return (r3(xy[0][1]), r3(xy[0][2])), (r3(xy[1][1]), r3(xy[1][2]))

    def routes(self, link, ox, oy):
        """伸び縮みさせた線の候補（動かない側の端から、角 1 つまで）"""
        _, _, pos, _, w = link
        a, b = self.ends(w)
        q = b if a == pos else a
        new = (r3(pos[0] + ox), r3(pos[1] + oy))
        if any(k is not link and k[4] is w for k in self.links):   # 両端とも動く線
            return q, [[((r3(q[0] + ox), r3(q[1] + oy)), new)]]
        corners = [(new[0], q[1]), (q[0], new[1])] if q[1] == pos[1] else [(q[0], new[1]), (new[0], q[1])]
        return q, [[seg for seg in ((q, c), (c, new)) if seg[0] != seg[1]] for c in corners]

    def fits(self, link, q, segs, ox, oy):
        on, (_, _, pos, d, w) = self.sch.on_wire, link
        new = segs[-1][1] if segs else None
        if not segs or (segs[-1][0][0] - new[0]) * d[0] + (segs[-1][0][1] - new[1]) * d[1] < 0:
            return False   # 長さが無くなる、または本体の側から入る
        both = any(k is not link and k[4] is w for k in self.links)
        others = [self.ends(k) for k in self.wires if k is not w]
        for p in self.points + [e for f in self.fixed + others for e in f]:
            if any(on(p, *seg) for seg in segs) != on(p, q, pos) and not (p in [e for e in self.ends(w)]):
                return False   # 触れていなかった物に触れる、触れていた物から離れる
        if any(on(e, *f) for seg in segs for e in seg if both or e != q for f in self.fixed):
            return False
        moved = [(r3(p[0] + ox), r3(p[1] + oy)) for s in self.syms for p, _, _ in self.sch.pins(s).values() if p not in (pos, q)]
        if any(on(p, *seg) for p in moved for seg in segs):
            return False
        for r, _ in self.bodies:
            through = lambda seg: (max(min(seg[0][0], seg[1][0]), r[0] + 0.1) < min(max(seg[0][0], seg[1][0]), r[2] - 0.1) + 0.001
                                   and max(min(seg[0][1], seg[1][1]), r[1] + 0.1) < min(max(seg[0][1], seg[1][1]), r[3] - 0.1) + 0.001)
            if any(through(seg) for seg in segs) and not through((q, pos)):
                return False
        return True

    def plan(self, ox, oy):
        """→ (伸ばす線 [(線, 新しい線分)], 切る端子)"""
        keep, cut = [], []
        for link in self.links:
            if link[4] is None:
                cut.append(link)
                continue
            q, routes = self.routes(link, ox, oy)
            segs = next((r for r in routes if self.fits(link, q, r, ox, oy)), None)
            if segs is None:
                cut.append(link)
            elif not any(w is link[4] for w, _ in keep):
                keep.append((link[4], segs))
        return [(w, r) for w, r in keep if not any(k[4] is w for k in cut)], cut

    def trouble(self, ox, oy):
        """そこまでずらすと困ること: (重なる物, 触れてつながってしまう物)"""
        sch, (keep, cut) = self.sch, self.plan(ox, oy)
        around = (self.bodies, self.fixed + [self.ends(k[4]) for k in cut if k[4] is not None], self.points)
        over, touch = [], []
        for s in self.syms:
            m = copy.deepcopy(s)
            sch.shift(m, ox, oy)
            more = sch.clash(m, [k[1] for k in cut if k[0] is s], around)
            over, touch = over + more[0], touch + [f"{sch.ref(s)} の端子 {n}" for n in more[1]]
        for e in copy.deepcopy(self.along):
            sch.shift(e, ox, oy)
            if e[0] == "symbol":
                more = sch.clash(e, [], around)
                over, touch = over + more[0], touch + [sch.ref(e)] * bool(more[1])
                continue
            ends = self.ends(e) if e[0] == "wire" else (sch.spot(e),) * 2
            if any(sch.on_wire(p, *w) for p in ends for w in around[1]) or \
               any(sch.on_wire(p, *ends) for p in around[2] + [p for w in around[1] for p in w]):
                touch.append("一緒に動く線かラベル")
        return list(dict.fromkeys(over)), list(dict.fromkeys(touch))

    def free(self, dx, dy):
        """近くで、何にも重ならず触れないずらし方。線を切らずに済む所を先に"""
        steps = sorted(((i * 2.54, j * 2.54) for i in range(-16, 17) for j in range(-16, 17)), key=lambda v: math.hypot(*v))
        spots = [(r3(dx + i), r3(dy + j)) for i, j in steps]
        inside = [v for v in spots if v != (0, 0) and all(min(p + o for p, o in zip(self.sch.spot(s), v)) > 20 for s in self.syms)]
        good = []
        for v in inside:
            if self.trouble(*v) == ([], []):
                good.append(v)
                if not self.plan(*v)[1]:
                    return v
                if len(good) == 12:
                    break
        return good[0] if good else None

    def apply(self, ox, oy, name):
        """回路図に入れる → 切ってラベルでつないだ端子 [(部品, 端子, ラベル)]"""
        sch, (keep, cut) = self.sch, self.plan(ox, oy)
        named = [(k, name(sch.ref(k[0]), k[1])) for k in cut]   # 名前が要る誤りは、何かを変える前に
        for (_, _, pos, d, _), label in named:
            sch.label(label, pos, sch._wire_dir(pos, d) if sch.wires_at(pos) else (-d[0], -d[1]))
        for w, segs in keep:
            for v, p in zip(sx.find(sx.one(w, "pts"), "xy"), segs[0]):
                v[1:3] = [num(p[0]), num(p[1])]
            for seg in segs[1:]:
                sch.wire(*seg)
        for e in self.syms + self.along:
            sch.shift(e, ox, oy)
        for (s, n, _, _, _), label in named:
            sch.stub_label(label, *sch.pins(s)[n][:2])
        return [(sch.ref(k[0]), k[1], label) for k, label in named]


def load_nets(sch):
    """回路図 → ({(部品番号, 端子): ネット名}, (部品, ネット))"""
    comps, nets = schnet.netlist(sch)
    return {(r, p): name for name, nodes in nets.items() for r, p, _ in nodes}, (comps, nets)


PIN_KIND = {"input": "入力", "output": "出力", "bidirectional": "双方向", "tri_state": "3 状態", "passive": "受け身",
            "free": "自由", "unspecified": "指定なし", "power_in": "電源の入力", "power_out": "電源の出力",
            "open_collector": "オープンコレクタ", "open_emitter": "オープンエミッタ", "no_connect": "つながない"}
KNOWN_FIELDS = ("Reference", "Value", "Footprint", "Datasheet", "Description")
DIRECT = ("noconnect", "set", "tidy", "info")


def direct(argv):
    """kicad-plus sch noconnect|set|tidy|info <回路図> ...: 手順ファイルなしで 1 つの命令を回路図に（既定は上書き。
    前の版は .kicad-plus/backup/ に控える。変わらなければ書かない）"""
    cmd = argv[0]
    ap = argparse.ArgumentParser(prog=f"kicad-plus sch {cmd}", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 description={"noconnect": "使わない端子に未接続の印（×）を、端子の接続点に付ける",
                                              "set": "部品の欄か属性（部品表から除く・基板から除く・DNP など）を変える",
                                              "tidy": "どの端子にもつながらない線・ラベルを消す",
                                              "info": "部品の値・欄・端子（位置とネット）"}[cmd], epilog=__doc__)
    ap.add_argument("schematic")
    if cmd != "tidy":
        ap.add_argument("target", help="noconnect は 部品.端子 の並び（A1.1,A1.D1/TX。端子は番号か名前）、set・info は部品（H1,H2 / H* / H1-H4）。info はライブラリの記号（Device:LED）も")
    if cmd == "set":
        ap.add_argument("field", nargs="*", help="欄の名前と値（例: Value 10k）。属性なら下の --… を使う")
    ap.add_argument("-o", "--output", help="別の名前で書く（省くと上書き）")
    ap.add_argument("--no-check", action="store_true", help="書いたあとの接続・部品表の差と ERC を省く")
    ap.add_argument("--json", action="store_true", help="結果を JSON で")
    known = list(Sch.ATTRS) if cmd == "set" else []
    flags = [x for x in argv[1:] if x in known]
    a = ap.parse_args([x for x in argv[1:] if x not in known])
    if not Path(a.schematic).is_file():
        ap.error(f"回路図が無い: {a.schematic}")
    sch = Sch(a.schematic)
    if cmd in ("info", "noconnect"):   # noconnect: ラベルでほかの端子とつながる端子を見分ける
        sch.netname, (_, sch.netnodes) = load_nets(a.schematic)
    if cmd == "info":
        if a.json:
            print(json.dumps(sch.lib_info(a.target) if ":" in a.target else sch.info(a.target), ensure_ascii=False, indent=1))
        else:
            sch.cmd_info([a.target])
        return 0
    with contextlib.redirect_stdout(sys.stderr if a.json else sys.stdout):   # --json のときは標準出力を JSON だけに
        _direct_edit(sch, cmd, a, flags, ap)
    return _direct_save(sch, cmd, a)


def _direct_edit(sch, cmd, a, flags, ap):
    if cmd == "set":
        if flags and a.field:
            ap.error("欄（名前 値）と属性（--exclude-from-bom など）は別々に")
        if not flags and len(a.field) != 2:
            ap.error("set <回路図> <部品> <欄> <値> か、set <回路図> <部品> --exclude-from-bom などの属性")
        sch.cmd_set([a.target] + (flags or a.field))
    elif cmd == "tidy":
        sch.cmd_tidy([])
    else:
        sch.cmd_noconnect([a.target])


def _direct_save(sch, cmd, a):
    out = Path(a.output) if a.output else Path(a.schematic)
    changed = bool(sch.log)
    saved = None
    if changed:
        before = load_nets(a.schematic)[1] if not a.no_check else None
        if kwork.same_file(out, a.schematic):
            saved = kwork.backup(a.schematic, f"sch-{cmd}")
        sch.save(out)
    elif not kwork.same_file(out, a.schematic):
        shutil.copy(a.schematic, out)
    res = dict(sch.result, schematic=str(out), changed=changed, backup=str(saved) if saved else None)
    if changed and not a.no_check:
        _, after = load_nets(out)
        rows, n = schnet.bom_diff(before, after)
        res["net_diff"] = schnet.net_diff(before, after)
        s_, lines, k = schnet.erc(out, kwork.scratch())
        res["erc"] = s_
        if not a.json:
            print(f"--- 部品表の差({n} 個)\n" + ("\n".join(rows) or "なし"))
            print(f"--- 接続の差({len(res['net_diff'])} ネット)\n" + ("\n".join(res["net_diff"]) or "なし"))
            print(f"--- ERC: {s_}")
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    elif changed:
        print(f"→ {out}" + kwork.note(out, saved))
    else:
        print(f"変わる所は無かった（{out} はそのまま）")
    return 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] in DIRECT:
        return direct(sys.argv[1:])
    ap = argparse.ArgumentParser(description="画面なしで回路図を直す", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__)
    ap.add_argument("input", metavar="回路図.kicad_sch")
    ap.add_argument("output", metavar="[出力.kicad_sch]", help="省くと上書き（前の版は .kicad-plus/backup/ に）。- なら書かない")
    ap.add_argument("steps", metavar="手順.txt", nargs="?", help="手順のファイル。- なら標準入力")
    ap.add_argument("--instructions", help="画面で同じ操作をするための指示書(Markdown)")
    ap.add_argument("--no-check", action="store_true", help="保存後の接続・部品表の差と ERC を省く(ほかの道具から続けて呼ぶとき)")
    ap.add_argument("--root", metavar="回路図.kicad_sch", help="このシートを含む一番上の回路図（階層の中のシートを直すとき）")
    ap.add_argument("--json", action="store_true", help="結果を JSON で（接続・部品表の差、ERC、画面でする手順）")
    a = ap.parse_args()
    if a.steps is None:   # kicad-plus sch 回路図 手順.txt（route と同じ形。上書き）
        if a.output.endswith(".kicad_sch"):
            ap.error("手順のファイルが無い（kicad-plus sch 回路図.kicad_sch [出力.kicad_sch] 手順.txt。- なら標準入力）")
        a.output, a.steps = a.input, a.output
    elif a.steps.endswith(".kicad_sch"):
        ap.error(f"順が違う: 手順のファイルは最後（kicad-plus sch {a.input} {a.steps} {a.output}）")

    if not Path(a.input).is_file():
        ap.error(f"回路図が無い: {a.input}")
    if a.steps != "-" and not Path(a.steps).is_file():
        ap.error(f"手順ファイルが無い: {a.steps}")
    if a.root and a.output != "-" and not kwork.same_file(a.output, a.input):
        ap.error("--root のときは上書きか - だけ（階層の中のシートは、元の場所に無いと確かめられない）")
    with contextlib.redirect_stdout(sys.stderr if a.json else sys.stdout):   # --json のときは標準出力を JSON だけに
        res = run_steps(a)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    return res["rc"]


def run_steps(a):
    """手順を流して保存し、確かめる → 結果（rc は終了コード）"""
    root = a.root or a.input
    sch = Sch(a.input, a.root)
    sch.netname, before = load_nets(root)
    sch.netnodes = before[1]
    sch.others = references(root) - {sch.ref(x) for x in sch.symbols()}
    text = sys.stdin.read() if a.steps == "-" else Path(a.steps).read_text(encoding="utf-8")
    for ln, line in enumerate(text.splitlines(), 1):
        line = strip_comment(line)
        if not line:
            continue
        try:
            t = shlex.split(line)
        except ValueError as e:
            raise SystemExit(f"{ln} 行目「{line}」の引用符が閉じていない({e})")
        f = getattr(sch, f"cmd_{t[0]}", None)
        if not f:
            raise SystemExit(f"{ln} 行目: 命令 {t[0]} が無い(info/set/rename/symbol/delete/move/insert/add/label/noconnect/tidy/text/title)")
        try:
            f(t[1:])
        except (IndexError, ValueError) as e:
            why = "足りない" if isinstance(e, IndexError) else f"違う({number_words(e)})"
            raise SystemExit(f"{ln} 行目「{line}」の書き方が{why}。回路図は書いていない（書き方は kicad-plus sch --help）")
        except SystemExit as e:   # 無い部品・無い端子など。どの行かを付ける
            if isinstance(e.code, str) and not re.match(r"\d+ 行目", e.code):
                raise SystemExit(f"{ln} 行目「{line}」: {e.code}。回路図は書いていない")
            raise

    if a.output == "-":
        where = trial_copy(root)
        out = where.get(Path(a.input).resolve())
        if out is None:
            raise SystemExit(f"{a.input} は {root} の中で使われていない")
        root = where[Path(root).resolve()]
    else:
        out = Path(a.output)
    if not sch.log and a.output == "-":
        return {"rc": 0, "steps": [], "notes": sch.notes}
    sch.finish()
    saved = kwork.backup(a.input, "sch") if sch.log and kwork.same_file(out, a.input) else None
    sch.save(out)
    if a.no_check:
        print(f"→ {out}" + kwork.note(out, saved))
        return {"rc": 0, "steps": sch.log}

    # 確かめる: 接続・部品表の差と ERC
    if a.root is None:
        root = out
    _, after = load_nets(root)
    rows, n = schnet.bom_diff(before, after)
    nd = schnet.net_diff(before, after)
    print(f"\n--- 部品表の差({n} 個)")
    print("\n".join(rows) or "なし")
    print(f"--- 接続の差({len(nd)} ネット)")
    print("\n".join(nd) or "なし")
    s, lines, k = schnet.erc(root, kwork.scratch())
    print(f"--- ERC: {s}")
    if lines and k:
        print("\n".join(lines[:20]))
    if a.instructions:
        md = [f"# 回路図の変更手順({Path(a.input).name})", "", "KiCad の回路図エディタで、上から順に:", ""]
        md += [f"{i + 1}. {x}" for i, x in enumerate(sch.log)]
        md += ["", "終わったら「回路図から基板を更新」(F8)で基板に反映する。", "",
               "## この変更で変わる接続", ""] + (nd or ["なし"])
        Path(a.instructions).write_text("\n".join(md) + "\n", encoding="utf-8")
        print(f"指示書 → {a.instructions}")
    if a.output != "-":
        print(f"→ {out}" + kwork.note(out, saved))
    return {"rc": 1 if k else 0, "steps": sch.log, "bom_diff": rows, "net_diff": nd, "erc": s, "erc_lines": lines,
            "notes": sch.notes, "clashes": sch.clashes}


if __name__ == "__main__":
    sys.exit(main())
