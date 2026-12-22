#!/usr/bin/env python3
"""
stepgeo: STEP（AP203/AP214/AP242 の B-rep）の外形の点（mm）。kicad-plus mech check-models・mech export の高さが使う

  python3 stepgeo.py <モデル.step> ...     箱（x0 y0 z0 x1 y1 z1）を表示

前は CARTESIAN_POINT を全部集めていた。それだと
  - 円柱・円板（縦の抵抗・電解コンデンサ・ディスクコンデンサ）は円の中心と縫い目の 1 点しか無く、XY の箱が線になる
    （試用のレポート: R_Axial_DIN0207_…_Vertical が「モデル 2.54×0」）
  - 平面・軸の置き方の点（形の外の点）も入り、箱が大きくなる（CP_Radial_D5.0mm が 10.1×10.1）
ので、稜線（EDGE_CURVE）の上の点で測る: 直線は端点、円・楕円の弧・B スプライン（有理も）は曲線の上を細かく
（節点の読めない B スプラインは制御点。曲線はその凸包の中なので箱は少し大きめになりうる）。組立品（NEXT_ASSEMBLY_USAGE_OCCURRENCE の子の置き方。
ITEM_DEFINED_TRANSFORMATION と MAPPED_ITEM）も重ねて置く。稜線の無いファイルは前と同じく CARTESIAN_POINT 全部。
"""
import math
import re
import sys
from pathlib import Path

# 実体: 番号 = 終わりの「;」まで（文字列の中の ; は飛ばす）
_ENT = re.compile(r"#(\d+)\s*=\s*((?:[^;']+|'[^']*')*)")
_REF = re.compile(r"#(\d+)")
_TYPE = re.compile(r"\s*([A-Z0-9_]+)\s*\(")
_PAREN = re.compile(r"[()]|'[^']*'")
_TOKEN = re.compile(r"'(?:[^']|'')*'|#\d+|\.[A-Z_]+\.|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|[(),$*]|[A-Z_]+")
ARC_STEPS = 48


class _Entities(dict):
    """DATA の中の 番号 → [(種類, 引数の文字列), ...]（複合の実体は種類が複数）。書いてあるままの文字列で持ち、
    聞かれたものだけ分ける（何万もの実体のうち、箱を測るのに要るのは一部）"""

    def __init__(self, text):
        m = re.search(r"\bDATA\s*;", text)
        super().__init__()
        self.raw = {int(n): t.strip() for n, t in _ENT.findall(text, m.end() if m else 0)}

    def __missing__(self, n):
        self[n] = _split_types(self.raw[n]) if n in self.raw else []
        return self[n]

    def named(self, part):
        """種類の名前に part を含みそうなものだけの (番号, 中身)"""
        return [(n, self[n]) for n, t in self.raw.items() if part in t]


def _split_types(s):
    """'NAME(args)' か '( A(args) B(args) )' → [(NAME, args), ...]"""
    if not s.startswith("("):
        m = _TYPE.match(s)
        if m and s.endswith(")"):   # ほとんどの実体は種類が 1 つ。最後の括弧まで
            return [(m.group(1), s[m.end():-1])]
    else:
        s = s[1:s.rfind(")")]
    out = []
    i, n = 0, len(s)
    while i < n:
        m = _TYPE.match(s, i)
        if not m:
            break
        depth, k = 1, n + 1
        for p in _PAREN.finditer(s, m.end()):
            depth += {"(": 1, ")": -1}.get(p.group(), 0)
            if not depth:
                k = p.end()
                break
        out.append((m.group(1), s[m.end():k - 1]))
        i = k
    return out


def _args(s):
    """引数の文字列 → 入れ子のリスト（#番号は ('ref', n)、数は float、文字列・列挙は文字列のまま）"""
    toks = _TOKEN.findall(s)
    stack = [[]]
    for t in toks:
        if t == "(":
            stack.append([])
        elif t == ")":
            v = stack.pop()
            stack[-1].append(v)
        elif t == ",":
            continue
        elif t.startswith("#"):
            stack[-1].append(("ref", int(t[1:])))
        elif t[0] in "-+.0123456789" and not t.startswith(".") or re.match(r"^[-+]?\.\d", t):
            stack[-1].append(float(t))
        else:
            stack[-1].append(t)
    return stack[0]


class Step:
    def __init__(self, text):
        self.e = _Entities(text)
        self.unit = 25.4 if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", text, re.I) else 1.0
        self._pa = {}     # 番号 → 置き方の枠
        self._read = {}   # (番号, 種類) → 引数。同じ点・向き・頂点を何本もの稜線が使う

    def typed(self, n, name):
        key = (n, name)
        if key not in self._read:
            self._read[key] = next((_args(a) for t, a in self.e[n] if t == name), None)
        return self._read[key]

    def types(self, n):
        return [t for t, _ in self.e[n]]

    def first(self, n):
        ts = self.e[n]
        return (ts[0][0], _args(ts[0][1])) if ts else (None, None)

    def point(self, r):
        a = self.typed(r[1], "CARTESIAN_POINT") if isinstance(r, tuple) else None
        if not a:
            return None
        c = [float(v) * self.unit for v in a[1]] + [0.0, 0.0]
        return tuple(c[:3])

    def direction(self, r, default):
        a = self.typed(r[1], "DIRECTION") if isinstance(r, tuple) else None
        if not a:
            return default
        v = [float(x) for x in a[1]] + [0.0, 0.0]
        L = math.sqrt(sum(x * x for x in v[:3])) or 1.0
        return tuple(x / L for x in v[:3])

    def placement(self, r):
        """AXIS2_PLACEMENT_3D → (原点, x, y, z)"""
        if not isinstance(r, tuple):
            return (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
        if r[1] in self._pa:
            return self._pa[r[1]]
        a = self.typed(r[1], "AXIS2_PLACEMENT_3D")
        if not a:
            res = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
        else:
            o = self.point(a[1]) or (0.0, 0.0, 0.0)
            z = self.direction(a[2], (0.0, 0.0, 1.0))
            x = self.direction(a[3] if len(a) > 3 else None, (1.0, 0.0, 0.0) if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0))
            d = sum(x[i] * z[i] for i in range(3))   # x を z に直交に
            x = tuple(x[i] - d * z[i] for i in range(3))
            L = math.sqrt(sum(v * v for v in x)) or 1.0
            x = tuple(v / L for v in x)
            y = (z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0])
            res = o, x, y, z
        self._pa[r[1]] = res
        return res

    # ------------------------------------------------------------ 稜線の点
    def vertex(self, r):
        a = self.typed(r[1], "VERTEX_POINT") if isinstance(r, tuple) else None
        return self.point(a[1]) if a else None

    def curve_points(self, cref, p1, p2, sense, depth=0):
        if depth > 4 or not isinstance(cref, tuple):
            return [p for p in (p1, p2) if p]
        n = cref[1]
        ts = self.types(n)
        if "CIRCLE" in ts or "ELLIPSE" in ts:
            kind = "CIRCLE" if "CIRCLE" in ts else "ELLIPSE"
            a = self.typed(n, kind)
            o, x, y, _ = self.placement(a[1])
            ra = float(a[2]) * self.unit
            rb = float(a[3]) * self.unit if kind == "ELLIPSE" else ra
            if ra <= 0 or rb <= 0:
                return [p for p in (p1, p2) if p]

            def ang(p):
                d = [p[i] - o[i] for i in range(3)]
                return math.atan2(sum(d[i] * y[i] for i in range(3)) / rb, sum(d[i] * x[i] for i in range(3)) / ra)
            if p1 is None or p2 is None or math.dist(p1, p2) < 1e-9:
                t0, span = 0.0, 2 * math.pi
            else:
                a1, a2 = ang(p1), ang(p2)
                if not sense:
                    a1, a2 = a2, a1
                span = (a2 - a1) % (2 * math.pi)
                t0 = a1
            pts = [p for p in (p1, p2) if p]
            for k in range(ARC_STEPS + 1):
                t = t0 + span * k / ARC_STEPS
                c, s = ra * math.cos(t), rb * math.sin(t)
                pts.append(tuple(o[i] + c * x[i] + s * y[i] for i in range(3)))
            return pts
        for kind in ("SURFACE_CURVE", "SEAM_CURVE", "INTERSECTION_CURVE"):
            a = self.typed(n, kind)
            if a:
                return self.curve_points(a[1], p1, p2, sense, depth + 1)
        bs = self.bspline(n)
        if bs:
            return [p for p in (p1, p2) if p] + bs
        a = self.typed(n, "TRIMMED_CURVE")
        if a:
            return self.curve_points(a[1], p1, p2, sense, depth + 1)
        a = self.typed(n, "POLYLINE")
        if a and isinstance(a[1], list):
            return [q for q in (self.point(r) for r in a[1]) if q]
        return [p for p in (p1, p2) if p]   # 直線ほか

    def bspline(self, n):
        """B スプライン（有理も）の上の点。節点が読めなければ制御点（曲線はその凸包の中）"""
        deg = ctrl = mults = knots = weights = None
        a = self.typed(n, "B_SPLINE_CURVE_WITH_KNOTS")
        if a and len(a) >= 9:        # 単純な実体: 名前, 次数, 制御点, 形, 閉じ, 自己交差, 重複度, 節点, 種類
            deg, ctrl, mults, knots = a[1], a[2], a[6], a[7]
        else:
            b = self.typed(n, "B_SPLINE_CURVE")   # 複合の実体: B_SPLINE_CURVE(次数, 制御点, …) B_SPLINE_CURVE_WITH_KNOTS(重複度, 節点, …)
            if b and len(b) >= 2:
                deg, ctrl = b[0], b[1]
                if a and len(a) >= 2:
                    mults, knots = a[0], a[1]
            w = self.typed(n, "RATIONAL_B_SPLINE_CURVE")
            if w and isinstance(w[0], list):
                weights = [float(v) for v in w[0]]
        if ctrl is None:
            for kind, i in (("BEZIER_CURVE", 2), ("QUASI_UNIFORM_CURVE", 2), ("UNIFORM_CURVE", 2)):
                c = self.typed(n, kind)
                if c and len(c) > i and isinstance(c[i], list):
                    ctrl = c[i]
                    break
        if not isinstance(ctrl, list):
            return None
        P = [self.point(r) for r in ctrl]
        if any(p is None for p in P):
            return [p for p in P if p]
        try:
            deg = int(deg)
            U = [float(k) for k, m in zip(knots, mults) for _ in range(int(m))]
        except (TypeError, ValueError):
            return P
        if len(U) != len(P) + deg + 1 or deg < 1:
            return P
        W = weights if weights and len(weights) == len(P) else [1.0] * len(P)
        out = []
        for span in range(deg, len(P)):
            u0, u1 = U[span], U[span + 1]
            if u1 <= u0:
                continue
            for k in range(9):
                u = u0 + (u1 - u0) * k / 8
                # de Boor（同次座標）
                d = [[P[j][0] * W[j], P[j][1] * W[j], P[j][2] * W[j], W[j]] for j in range(span - deg, span + 1)]
                for r in range(1, deg + 1):
                    for j in range(deg, r - 1, -1):
                        i = span - deg + j
                        den = U[i + deg - r + 1] - U[i]
                        al = (u - U[i]) / den if den else 0.0
                        d[j] = [(1 - al) * d[j - 1][c] + al * d[j][c] for c in range(4)]
                h = d[deg]
                if h[3]:
                    out.append((h[0] / h[3], h[1] / h[3], h[2] / h[3]))
        return out or P

    def edge_points(self, n):
        a = self.typed(n, "EDGE_CURVE")
        if not a:
            return []
        return self.curve_points(a[3], self.vertex(a[1]), self.vertex(a[2]), a[4] != ".F.")

    # ------------------------------------------------------------ 組立品
    def reachable(self, start, stop):
        """start の実体からたどれる番号（stop の番号の先へは行かない）"""
        seen, todo = set(), list(start)
        while todo:
            n = todo.pop()
            if n in seen or n in stop:
                continue
            seen.add(n)
            todo.extend(map(int, _REF.findall(self.e.raw.get(n, ""))))
        return seen

    def points(self):
        reps = {n for n, ts in self.e.named("SHAPE_REPRESENTATION") if any(t.endswith("SHAPE_REPRESENTATION") for t, _ in ts)}
        edges = [n for n, ts in self.e.named("EDGE_CURVE") if ts and ts[0][0] == "EDGE_CURVE"]
        if not edges:
            return None
        # 同じ形の表し方どうし（変換なしの SHAPE_REPRESENTATION_RELATIONSHIP）はひとまとめ、変換つきは子 → 親
        parent = {r: r for r in reps}

        def root(r):
            while parent[r] != r:
                parent[r] = parent[parent[r]]
                r = parent[r]
            return r
        links = []   # (子, 親, 変換)
        for n, ts in self.e.named("REPRESENTATION_RELATIONSHIP"):
            names = [t for t, _ in ts]
            rr = next((_args(a) for t, a in ts if t in ("REPRESENTATION_RELATIONSHIP", "SHAPE_REPRESENTATION_RELATIONSHIP")), None)
            if not rr or len(rr) < 4 or not isinstance(rr[2], tuple) or not isinstance(rr[3], tuple):
                continue
            r1, r2 = rr[2][1], rr[3][1]
            if r1 not in reps or r2 not in reps:
                continue
            if "REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION" in names:
                t = self.typed(n, "REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION")
                idt = self.typed(t[0][1], "ITEM_DEFINED_TRANSFORMATION") if t and isinstance(t[0], tuple) else None
                if idt:
                    links.append((r1, r2, (idt[2], idt[3])))
                    continue
            a, b = root(r1), root(r2)
            if a != b:
                parent[a] = b
        # MAPPED_ITEM（形の表し方を置き方つきで使う）: 子 = 写される表し方、親 = MAPPED_ITEM を持つ表し方
        for n in reps:
            a = _args(self.e[n][0][1]) if self.e[n] else None
            for it in (a[1] if a and len(a) > 1 and isinstance(a[1], list) else []):
                mi = self.typed(it[1], "MAPPED_ITEM") if isinstance(it, tuple) else None
                rm = self.typed(mi[1][1], "REPRESENTATION_MAP") if mi and isinstance(mi[1], tuple) else None
                if rm and isinstance(rm[1], tuple) and rm[1][1] in reps:
                    links.append((rm[1][1], n, (rm[0], mi[2])))
        groups = {}
        for r in reps:
            groups.setdefault(root(r), set()).add(r)
        up = {}
        for c, p, tr in links:
            up.setdefault(root(c), []).append((root(p), tr))

        def world(g, depth=0):
            """g の座標 → いちばん上の座標の変換の一覧（同じ子が何度も使われれば複数）"""
            if depth > 20 or g not in up:
                return [None]
            out = []
            for p, (i1, i2) in up[g]:
                # ITEM_DEFINED_TRANSFORMATION(item1, item2): 子の座標の item1 の枠を、親の座標の item2 の枠に重ねる
                # （OCC の書き方: item1 = 子の原点の枠、item2 = 親の中の置き場所）
                for w in world(p, depth + 1):
                    out.append(((i1, i2), w))
            return out
        rep_items = {}
        for g, rs in groups.items():
            items = set()
            for r in rs:
                a = _args(self.e[r][0][1])
                if len(a) > 1 and isinstance(a[1], list):
                    items |= {x[1] for x in a[1] if isinstance(x, tuple)}
            rep_items[g] = items
        all_reps = set(reps)
        edge_set = set(edges)
        used = set()
        out = []
        for g in groups:
            if not rep_items[g]:
                continue
            mine = [n for n in self.reachable(rep_items[g], all_reps) if n in edge_set]
            if not mine:
                continue
            used.update(mine)
            local = [p for n in mine for p in self.edge_points(n)]
            for chain in world(g):
                pts = local
                while chain:
                    (i1, i2), chain = chain
                    pts = self._map(pts, i1, i2)
                out.extend(pts)
        # どの表し方にも入らない稜線（組立品の作りが読めないとき）は、そのままの座標で
        for n in edges:
            if n not in used:
                out.extend(self.edge_points(n))
        return out or None

    def _map(self, pts, i1, i2):
        o1, x1, y1, z1 = self.placement(i1)
        o2, x2, y2, z2 = self.placement(i2)
        out = []
        for p in pts:
            d = [p[i] - o1[i] for i in range(3)]
            l = (sum(d[i] * x1[i] for i in range(3)), sum(d[i] * y1[i] for i in range(3)), sum(d[i] * z1[i] for i in range(3)))
            out.append(tuple(o2[i] + l[0] * x2[i] + l[1] * y2[i] + l[2] * z2[i] for i in range(3)))
        return out


def all_cartesian(text):
    unit = 25.4 if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", text, re.I) else 1.0
    return [tuple(float(v) * unit for v in m.groups()) for m in re.finditer(
        r"CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(\s*([-\d.Ee+]+)\s*,\s*([-\d.Ee+]+)\s*,\s*([-\d.Ee+]+)\s*\)", text)]


def step_points(path):
    """STEP の外形の点（mm、モデルの座標）か None"""
    try:
        text = Path(path).read_text(errors="replace")
    except OSError:
        return None
    try:
        pts = Step(text).points()
    except (ValueError, IndexError, TypeError, KeyError, RecursionError):
        pts = None
    return pts or all_cartesian(text) or None


if __name__ == "__main__":
    for f in sys.argv[1:]:
        p = step_points(f)
        if not p:
            print(f"{f}: 点が無い")
            continue
        lo = [min(q[i] for q in p) for i in range(3)]
        hi = [max(q[i] for q in p) for i in range(3)]
        print(f"{f}: " + " ".join(f"{v:.3f}" for v in lo + hi) + f"  ({len(p)} 点)")
