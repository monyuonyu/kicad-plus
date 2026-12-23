#!/usr/bin/env python3
"""
kwork: 段ごとの道具の作業用フォルダ（.kicad-plus/）と、上書きの前の控え（kicad-plus clean / undo / history。2026-12-09）

外形 → 配置 → ベタ → 配線 → スティッチ → 修正 と段ごとに別の名前で保存すると、途中の基板（と、その横に写した
.kicad_pro）がプロジェクトのフォルダに散らばる（現場のレポート 2026-12-09 の KiCad 1）。
段の道具（finish・autoroute・route・silkfix・pcbsync・models --assign・mech import）は、出力を省くか入力と同じ名前に
すると 1 つの基板を上書きしていき、上書きの前の版を <基板のフォルダ>/.kicad-plus/backup/ に控える。
.kicad-plus/ には中身を git に入れないための .gitignore（*）を置く。

  kicad-plus history <基板>          控えの一覧（古い順。番号・段・時刻）
  kicad-plus undo <基板> [番号]      控えから戻す（番号を省くといちばん新しい控え。戻す前の今の版は backup/undone/ に）
  kicad-plus clean [フォルダ|基板 ...] [--dry-run]
                                     作業用フォルダ（.kicad-plus/）を消す（既定はいまのフォルダ）

前のやり方（段ごとに別の名前で書く）は、出力に別の名前を渡せば今までどおり動く（.kicad_pro も横に写す）。
"""
import argparse
import atexit
try:
    import jaargs  # noqa: F401  argparse の誤り・見出しを日本語に(tools/jaargs.py)
except ImportError:
    pass
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

import oserr

WORK = ".kicad-plus"
EXIT_NOT_WRITTEN = 4   # 書けなかった（fab・step と同じ番号）


def work_dir(near):
    """基板（かフォルダ）の横の作業用フォルダ。無ければ作り、git に入れないための .gitignore を置く"""
    p = Path(near).resolve()
    d = (p if p.is_dir() else p.parent) / WORK
    d.mkdir(exist_ok=True)
    gi = d / ".gitignore"
    if not gi.exists():
        gi.write_text("# kicad-plus の作業用フォルダ（途中の基板・控え）。git に入れない。kicad-plus clean で消せる\n*\n",
                      encoding="utf-8")
    return d


def scratch():
    """一時フォルダ。道具が終わるときに消す（前は drc・erc・stats などを 1 回流すたびに /tmp に 1 つずつ残った）"""
    d = tempfile.mkdtemp(prefix="kicad-plus-")
    atexit.register(shutil.rmtree, d, True)
    return Path(d)


def cli():
    """使う kicad-cli。KICAD_PLUS_CLI の指定 → 改良版の入口 → KiCad の kicad-cli の順（入口の無い Windows の版や、
    改良版を入れていない機械でも動くように）"""
    return os.environ.get("KICAD_PLUS_CLI") or shutil.which("kicad-cli-plus") or "kicad-cli"


def same_file(a, b):
    """a と b が同じファイルを指すか（まだ無いファイルは道筋で比べる）"""
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return os.path.abspath(a) == os.path.abspath(b)


def in_place(inp, out):
    """出力を省いたか、入力と同じなら上書き（True）"""
    return out is None or out == "" or same_file(inp, out)


_NAME = re.compile(r"^(?P<stem>.+)\.(?P<n>\d{3,})-(?P<step>[\w.-]+)(?P<ext>\.kicad_(?:pcb|sch))$")


def backups(board):
    """控えの一覧 [(番号, 段, 道筋)]（古い順）"""
    board = Path(board).resolve()
    d = board.parent / WORK / "backup"
    out = []
    if d.is_dir():
        for p in d.iterdir():
            m = _NAME.match(p.name)
            if m and m.group("stem") == board.stem and m.group("ext") == (board.suffix or ".kicad_pcb"):
                out.append((int(m.group("n")), m.group("step"), p))
    return sorted(out)


def backup(board, step):
    """上書きの前の版を .kicad-plus/backup/<名前>.<番号>-<段>.kicad_pcb に控える。控えの道筋を返す"""
    board = Path(board).resolve()
    if not board.is_file():
        return None
    step = re.sub(r"[^\w.-]", "_", step) or "step"
    try:
        d = work_dir(board) / "backup"
        d.mkdir(exist_ok=True)
        n = max((b[0] for b in backups(board)), default=0) + 1
        dst = d / f"{board.stem}.{n:03d}-{step}{board.suffix or '.kicad_pcb'}"
        shutil.copy2(board, dst)
    except OSError as e:   # 控えられないまま上書きはしない
        sys.stderr.write(f"前の版を控えられないので書かなかった: {board}（{oserr.why(e)}: {e.filename or ''}）\n")
        sys.exit(EXIT_NOT_WRITTEN)
    return dst


def unplaced(board):
    """未配置の部品: 外形（Edge.Cuts）のある基板で、部品の中心が外形の外にあるもの（pcbsync などが基板の外に
    仮置きした部品）。パッドの無い部品（ロゴなど）は数えない。[(部品番号, x, y)]。外形が無ければ空。
    board は pcbnew の BOARD"""
    import pcbnew
    if not any(d.GetLayer() == pcbnew.Edge_Cuts for d in board.GetDrawings()):
        return []
    poly = pcbnew.SHAPE_POLY_SET()
    try:
        ok = board.GetBoardPolygonOutlines(poly, False)
    except TypeError:   # 8.0.9 は引数の形が違う
        ok = board.GetBoardPolygonOutlines(poly)
    if not ok or poly.OutlineCount() == 0:
        return []
    out = []
    for f in board.GetFootprints():
        if len(f.Pads()) == 0:
            continue
        try:
            bb = f.GetBoundingBox(False)
        except TypeError:   # 8.0.9 は (文字を含める, 隠れた文字を含める) の 2 つ
            bb = f.GetBoundingBox(False, False)
        c = bb.Centre()
        if not poly.Contains(c):
            out.append((f.GetReference(), round(pcbnew.ToMM(f.GetPosition().x), 2), round(pcbnew.ToMM(f.GetPosition().y), 2)))
    return sorted(out, key=lambda r: (re.sub(r"\d", "", r[0]), int(re.sub(r"\D", "", r[0]) or 0)))


def outside(board):
    """発注してはいけない置き方の部品: パッドが 1 つも基板の上に無いもの（外形の外に残ったか、切り抜きの中）。
    端からはみ出すコネクタ（パッドは基板の上）は数えない。
    [{"ref", "x", "y", "cutout"}]。cutout は外形の内側の線（切り抜き）の中。外形が無い・閉じていなければ空"""
    import pcbnew
    if not any(d.GetLayer() == pcbnew.Edge_Cuts for d in board.GetDrawings()):
        return []
    poly = pcbnew.SHAPE_POLY_SET()
    try:
        ok = board.GetBoardPolygonOutlines(poly, False)
    except TypeError:   # 8.0.9 は引数の形が違う
        ok = board.GetBoardPolygonOutlines(poly)
    if not ok or poly.OutlineCount() == 0:
        return []
    out = []
    for f in board.GetFootprints():
        at = [p.GetPosition() for p in f.Pads()]
        if not at or any(poly.Contains(p) for p in at):
            continue
        cutout = any(poly.Outline(i).PointInside(p) for i in range(poly.OutlineCount()) for p in at)
        x, y = f.GetPosition().x, f.GetPosition().y
        out.append({"ref": f.GetReference(), "x": round(pcbnew.ToMM(x), 2), "y": round(pcbnew.ToMM(y), 2), "cutout": cutout})
    return sorted(out, key=lambda r: (re.sub(r"\d", "", r["ref"]), int(re.sub(r"\D", "", r["ref"]) or 0)))


# 基板のファイル形式の版（(version N)）と KiCad の版。N はその版で最後に変わった日付。おおよその対応
# （6.0 = 20211014、7.0 = 20221018、8.0 = 20240108、9.0 = 20241229、10.0 = 2026…）
_BOARD_VERSIONS = ((20211014, 6), (20221018, 7), (20240108, 8), (20241229, 9))


def file_version(path):
    """基板（.kicad_pcb）の (version N) → N。読めなければ None"""
    try:
        with open(path, "rb") as f:
            head = f.read(4096).decode("utf-8", "replace")
    except OSError:
        return None
    m = re.search(r"\(version\s+(\d+)\)", head)
    return int(m.group(1)) if m else None


def kicad_major(version):
    """ファイル形式の版 → それを書く KiCad の版（6〜10。おおよそ）"""
    for v, major in _BOARD_VERSIONS:
        if version <= v:
            return major
    return 10


def other_build(major):
    """ほかの版の kicad-plus のビルド（環境変数 KICAD_PLUS_BUILD_<版>。例 KICAD_PLUS_BUILD_8=/opt/kicad-plus-8.0.9/build）。
    pcbnew の Python モジュールがあれば、その道筋"""
    d = os.environ.get(f"KICAD_PLUS_BUILD_{major}")
    if d and list(Path(d).glob("pcbnew/_pcbnew*.so")):
        return d
    return None


class BoardLoadError(Exception):
    """基板を読めなかった（理由つき）"""


def load_board(path):
    """pcbnew で基板を読む。読めなければ理由つきの BoardLoadError（試用のレポート: silkfix が
    'NoneType' object has no attribute 'GetBoardEdgesBoundingBox' で落ちた）。

    pcbnew.LoadBoard は読めないとき例外を出さずに None を返す（KiCad の pcbnew_scripting_helpers.cpp が
    例外を全部捕まえる）。None になる主な場合:
      - 名前が .kicad_pcb で終わらない（KiCad 4 以前の形式として読もうとする）→ 中身が (kicad_pcb なら S 式で読み直す
      - ファイルの形式がこの pcbnew より新しい（version N が大きい）
      - 中身の書き間違い・先頭の BOM など
    kicad-route（kicad_route）は S 式の読み手を直接使うので、名前に関わらず読める。こちらもそれに合わせる。
    2 回目からの wx の注意（画像の読み手の重複）は捨てる"""
    import pcbnew
    p = Path(path)
    if p.is_dir() or p.suffix == ".kicad_pro":   # フォルダ・プロジェクトを渡された: 同じ名前の基板
        cand = sorted(p.glob("*.kicad_pcb")) if p.is_dir() else [p.with_suffix(".kicad_pcb")]
        cand = [c for c in cand if c.is_file()]
        if len(cand) != 1:
            raise BoardLoadError(f"基板（.kicad_pcb）を 1 つに決められない: {path}")
        p = cand[0]
    if not p.is_file():
        raise BoardLoadError(f"ファイルがない: {path}")
    try:
        with open(p, "rb") as f:
            head = f.read(4096)
    except OSError as e:
        raise BoardLoadError(f"読めない: {path}（{oserr.why(e)}）")
    sys.stderr.flush()
    keep = os.dup(2)
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 2)
    try:
        try:
            b = pcbnew.LoadBoard(str(p))
        except (OSError, RuntimeError):   # 8.0.9 は知らない拡張子で None でなく OSError("Unknown file type")
            b = None
        if b is None and p.suffix != ".kicad_pcb" and head.lstrip().startswith(b"(kicad_pcb"):
            # 名前の違いだけ。S 式の読み手で直接（中身が (kicad_pcb で始まらないと C++ の例外で落ちるので確かめてから）
            io = getattr(pcbnew, "PCB_IO_KICAD_SEXPR", None) or getattr(pcbnew, "PCB_PLUGIN")
            try:
                b = io().LoadBoard(str(p), None)
            except (OSError, RuntimeError):
                b = None
    finally:
        os.dup2(keep, 2)
        os.close(null)
        os.close(keep)
    if b is not None:
        return b
    why = []
    if head.startswith(b"\xef\xbb\xbf"):
        why.append("先頭に BOM（EF BB BF）が付いている。BOM なしの UTF-8 で保存し直す")
    elif not head.lstrip().startswith(b"(kicad_pcb"):
        why.append("KiCad の基板の形式（(kicad_pcb で始まる S 式）ではない")
    fv = file_version(p)
    wv = int(getattr(pcbnew, "SEXPR_BOARD_FILE_VERSION", 0) or 0)
    if fv and wv and fv > wv:
        why.append(f"ファイルの形式（version {fv}、KiCad {kicad_major(fv)} 以降）がこの pcbnew（version {wv}、"
                   f"KiCad {kicad_major(wv)}）より新しい。新しい版の kicad-plus を使う")
    if not why:
        why.append("pcbnew が読み込みに失敗した（中身の書き間違いなど）。KiCad で開けるか、"
                   f"kicad-cli pcb drc {p} の誤りの表示で確かめる")
    raise BoardLoadError(f"基板を読めない: {path}\n  " + "\n  ".join(why))


def open_board(path):
    """道具の入口で基板を読む。読めなければ理由を標準エラーに出して終了コード 2 で終わる"""
    try:
        return load_board(path)
    except BoardLoadError as e:
        sys.stderr.write(f"{e}\n")
        sys.stderr.flush()
        sys.exit(2)


def need_board(path):
    """基板として読めるか（pcbnew なしで）。読めなければ理由を出して終了コード 2 で終わる。→ 読んだ中身"""
    import sx
    if not Path(path).is_file():
        sys.stderr.write(f"基板がない: {path}\n")
        sys.exit(2)
    try:
        tree = sx.read(path)
    except sx.Broken as e:   # 空・途中で切れた・文字コードの違い
        sys.stderr.write(f"基板を読めない: {e}\n")
        sys.exit(2)
    if not tree or tree[0] != "kicad_pcb":
        sys.stderr.write(f"基板を読めない: {path}（KiCad の基板の形式（(kicad_pcb で始まる S 式）ではない）\n")
        sys.exit(2)
    return tree


def write_board(path, board):
    """基板を書く。pcbnew.SaveBoard は書けなくても例外を出さず False を返すだけなので、ここで確かめる（前は
    書けない場所でも「書いた」と言って終了コード 0 だった）。書けなければ理由を出して終了コード 4 で終わる"""
    import pcbnew
    p = Path(path)
    why = ""
    try:
        p.resolve().parent.mkdir(parents=True, exist_ok=True)
        ok = pcbnew.SaveBoard(str(p), board) is not False
    except (OSError, RuntimeError) as e:
        ok, why = False, f"（{oserr.why(e)}）"
    if ok and p.is_file():
        return
    if not why and p.is_dir():
        why = "（同じ名前のフォルダがある）"
    elif not why and not os.access(p if p.exists() else p.resolve().parent, os.W_OK):
        why = "（書き込みの権限が無い）"
    sys.stderr.write(f"基板を書けなかった: {path}{why}\n")
    sys.stderr.flush()
    sys.exit(EXIT_NOT_WRITTEN)


def note(board, saved):
    """上書きしたときの 1 行の案内"""
    return f"（上書き。前の版は {os.path.relpath(saved)} に控えた。戻すには kicad-plus undo {os.path.relpath(board)}）" if saved else ""


def cmd_history(a):
    bs = backups(a.board)
    if not bs and not Path(a.board).exists():
        print(f"ファイルがない: {a.board}", file=sys.stderr)
        return 2
    if not bs:
        print(f"控えは無い（{Path(a.board).resolve().parent / WORK / 'backup'}）")
        return 0
    for n, step, p in bs:
        print(f"  {n:3d}  {step:12s} {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(p.stat().st_mtime))}  {os.path.relpath(p)}")
    print(f"（{len(bs)} 個。kicad-plus undo {a.board} [番号] で戻す。番号の控えは、その段を当てる前の版）")
    return 0


def _free(p):
    """まだ無い名前（あれば -2・-3 … を付ける）。同じ秒に続けて undo しても、前に取っておいた版を上書きしない"""
    q, i = p, 2
    while q.exists():
        q = p.with_name(f"{p.stem}-{i}{p.suffix}")
        i += 1
    return q


def cmd_undo(a):
    board = Path(a.board)
    bs = backups(board)
    if not bs:
        print(f"戻せる控えが無い: {board}", file=sys.stderr)
        return 1
    pick = bs[-1] if a.number is None else next((b for b in bs if b[0] == a.number), None)
    if pick is None:
        print(f"番号 {a.number} の控えが無い（kicad-plus history {board} で一覧）", file=sys.stderr)
        return 1
    n, step, src = pick
    cur = None
    if board.exists():
        # 戻す前の版は番号の列の外（backup/undone/）に置く（列に入れると、次の undo がそれに「戻して」しまう）
        ud = src.parent / "undone"
        ud.mkdir(exist_ok=True)
        cur = _free(ud / f"{board.stem}.{time.strftime('%Y%m%d-%H%M%S')}{board.suffix or '.kicad_pcb'}")
        shutil.copy2(board, cur)
    shutil.copy2(src, board)
    # 戻した控えは消す（続けて undo すると、もう 1 つ前に戻る）。それより後の控えは undone/ へ
    src.unlink()
    for m, _, later in bs:
        if m > n:
            (later.parent / "undone").mkdir(exist_ok=True)
            later.rename(_free(later.parent / "undone" / later.name))
    print(f"{board} を控え {n}（{step} の前の版）に戻した" + (f"。戻す前の版は {os.path.relpath(cur)}" if cur else ""))
    return 0


def cmd_clean(a):
    targets = a.paths or ["."]
    found = 0
    # 無い道筋（打ち間違い）で、その親のフォルダの控えを消さない（前は「clean 打ち間違い」がいまのフォルダの控えを全部消した）
    gone = [t for t in targets if not Path(t).exists()]
    if gone:
        print("無い: " + "、".join(gone) + "（何も消していない）", file=sys.stderr)
        return 2
    for t in targets:
        p = Path(t)
        d = (p if p.is_dir() else p.parent) / WORK
        if p.name == WORK and p.is_dir():
            d = p
        if not d.is_dir():
            continue
        files = [x for x in d.rglob("*") if x.is_file()]
        size = sum(x.stat().st_size for x in files)
        found += 1
        if a.dry_run:
            print(f"消す予定: {d}（{len(files)} ファイル、{size / 1024:.0f} KB）")
        else:
            shutil.rmtree(d)
            print(f"消した: {d}（{len(files)} ファイル、{size / 1024:.0f} KB）")
    if not found:
        print("作業用フォルダ（.kicad-plus/）は無い: " + "、".join(targets))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kicad-plus", description="作業用フォルダ（.kicad-plus/）と控え",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sp = ap.add_subparsers(dest="cmd", required=True)
    h = sp.add_parser("history", help="控えの一覧")
    h.add_argument("board")
    u = sp.add_parser("undo", help="控えから戻す")
    u.add_argument("board")
    u.add_argument("number", nargs="?", type=int)
    c = sp.add_parser("clean", help="作業用フォルダを消す")
    c.add_argument("paths", nargs="*")
    c.add_argument("--dry-run", action="store_true", help="消さずに、消す物を表示")
    b = sp.add_parser("backup", help="（道具の中から使う）上書きの前の版を控える")
    b.add_argument("board")
    b.add_argument("step")
    o = sp.add_parser("outside", help="（道具の中から使う）基板の上に無い部品を JSON で")
    o.add_argument("board")
    a = ap.parse_args(argv)
    if a.cmd == "outside":
        import json
        print(json.dumps(outside(open_board(a.board)), ensure_ascii=False))
        return 0
    if a.cmd == "backup":
        p = backup(a.board, a.step)
        if p:
            print(os.path.relpath(p))
        return 0
    return {"history": cmd_history, "undo": cmd_undo, "clean": cmd_clean}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
