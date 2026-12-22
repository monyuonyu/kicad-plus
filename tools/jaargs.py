"""argparse の誤りと見出しを日本語にする(import するだけで効く)

kicad-plus の道具は案内を日本語で出すのに、引数の誤りだけ argparse の英語
("usage: ... error: unrecognized arguments") だった(試用レポート 2026-12 の K8)。
argparse は文言を実行時に argparse._ / argparse.ngettext で引くので、そこを差し替える。
訳の無い文言は英語のまま。終了コード(誤りは 2)は変えない。
"""
import argparse
import atexit
import os
import sys

import oserr

JA = {
    "usage: ": "使い方: ",
    "positional arguments": "引数",
    "options": "オプション",
    "optional arguments": "オプション",
    "show this help message and exit": "この説明を出して終わる",
    "%(prog)s: error: %(message)s\n": "%(prog)s: 引数の誤り: %(message)s\n(使い方は %(prog)s --help)\n",
    "unrecognized arguments: %s": "知らない引数: %s",
    "the following arguments are required: %s": "足りない引数: %s",
    "one of the arguments %s is required": "%s のどれかが要る",
    "expected one argument": "値が 1 つ要る",
    "expected at most one argument": "値は 1 つまで",
    "expected at least one argument": "値が 1 つ以上要る",
    "argument %(argument_name)s: %(message)s": "%(argument_name)s: %(message)s",
    "invalid choice: %(value)r (choose from %(choices)s)": "選べない値: %(value)r(選べるのは %(choices)s)",
    "invalid %(type)s value: %(value)r": "値が %(type)s として読めない: %(value)r",
    "ambiguous option: %(option)s could match %(matches)s": "あいまいなオプション: %(option)s(候補 %(matches)s)",
    "not allowed with argument %s": "%s と一緒には使えない",
    "ignored explicit argument %r": "値は取らない: %r",
    " (default: %(default)s)": "(既定 %(default)s)",
}
JA_N = {
    "expected %s argument": "値が %s 個要る",
    "expected %s arguments": "値が %s 個要る",
}


def _(text):
    return JA.get(text, text)


def ngettext(singular, plural, n):
    text = singular if n == 1 else plural
    return JA_N.get(text, text)


argparse._ = _
argparse.ngettext = ngettext

# 使い方の行の名前: 道具のファイル名(kdrc.py)ではなく、打った命令(kicad-plus drc)を出す
PROG = {
    "kdrc.py": "kicad-plus drc", "kfab.py": "kicad-plus fab", "kwhy.py": "kicad-plus why", "kview.py": "kicad-plus view",
    "kautoroute.py": "kicad-plus autoroute", "kfinish.py": "kicad-plus finish", "kerc.py": "kicad-plus erc",
    "knetlist.py": "kicad-plus netlist", "kbom.py": "kicad-plus bom", "k3d.py": "kicad-plus models",
    "kingest.py": "kicad-plus ingest", "kstats.py": "kicad-plus stats", "kdoctor.py": "kicad-plus doctor",
    "pcbsync.py": "kicad-plus pcbsync", "silkfix.py": "kicad-plus silkfix", "klint.py": "kicad-plus lint",
    "ksch.py": "kicad-plus sch", "review.py": "kicad-plus review", "ksim.py": "kicad-plus sim",
}
_init = argparse.ArgumentParser.__init__


def _init_with_prog(self, *args, **kw):
    if not args and kw.get("prog") is None:
        name = PROG.get(os.path.basename(sys.argv[0] or ""))
        if name:
            kw["prog"] = name
    _init(self, *args, **kw)


argparse.ArgumentParser.__init__ = _init_with_prog

# help を書いていない引数の説明。同じ名前は同じ意味で使っているので 1 か所に置く（add_argument に help があればそちら）
BOARD, SCH = "基板（.kicad_pcb）", "回路図（.kicad_sch）"
HELP = {
    "board": BOARD, "pcb": BOARD, "schematic": SCH, "sch": SCH, "design": "回路図か基板", "input": "読む基板（.kicad_pcb）",
    "out": "出力（省くと入力の名前から決める）", "output": "出力（省くと入力の名前から決める）", "json": "結果を JSON で",
    "dry_run": "書かずに、することだけ表示",
}
# 使い方の行での呼び名（{outline,zone,…} input [output] のような英語の並びにしない）
NAME = {"board": "基板", "pcb": "基板", "schematic": "回路図", "sch": "回路図", "design": "設計", "input": "入力", "out": "出力",
        "output": "出力", "what": "すること", "views": "視点", "target": "部品", "field": "欄と値", "new": "新しい版", "old": "前の版",
        "bom": "部品表", "spec": "手順", "number": "番号", "paths": "フォルダ", "json_file": "JSON"}
HELP_OF = {
    "kautoroute.py": {"passes": "配線をやり直す回数の上限（既定 20）", "timeout": "打ち切るまでの秒数（既定 600）",
                      "threads": "使うスレッドの数（既定は Freerouting に任せる）", "rip_up": "今ある配線を消してから引く",
                      "keep_stubs": "行き止まりの切れ端の配線を消さずに残す", "jar": "使う freerouting.jar"},
    "kbom.py": {"bom": "照合する部品表（.xlsx・.csv）", "pn": "品番", "pitch": "確かめたリード間隔 mm", "xlsx": "直す部品表（.xlsx）"},
    "kdrc.py": {"refill": "ベタを塗り直してから調べる（基板は書き換えない）",
                "strict": "KiCad の DRC が見逃すこと（ネットの無い端子・クラスより細い配線・古いベタ）も調べる",
                "stale": "古いベタ（塗り直すと結果が変わる）だけを足して調べる"},
    "kfinish.py": {"what": "outline 外形／zone ベタ／stitch ビアを並べる／islands 浮いたベタを消す／widen 電流に合わせて太く／fill 塗り直す"},
    "kingest.py": {"board": "Zener の出した基板（.kicad_pcb）", "out": "書き出すフォルダ", "intent": "設計の約束（intent.json）"},
    "k3d.py": {"map": "割り当て表（既定は基板の隣の 3dmodels.toml）"},
    "klint.py": {"md": "結果を Markdown でも書く先"},
    "kmech.py": {"json_file": "機構の JSON（docs/mech-bridge.md）"},
    "krender.py": {"views": "視点。top・bottom・left・right・front・back・iso・iso-hq（カンマで並べると複数。既定 iso）",
                   "width": "画像の幅（既定 1600）", "height_px": "画像の高さ（既定 1200）"},
    "ksim.py": {"spec": "手順ファイル（.toml）", "out": "結果を書くフォルダ", "runs": "ばらつきの回数（手順の値を上書き）"},
    "kview.py": {"out": "書き出す画像（.png）", "net": "明るく描くネット（何度でも。* ? も使える）",
                 "drc": "DRC の違反・未配線・基板の外の部品に印", "ref": "部品番号を描く", "layers": "描く銅の層（F.Cu,B.Cu。既定は全部）",
                 "region": "拡大して描く範囲 mm（x0,y0,x1,y1）", "size": "画像の長い辺の点の数（既定 1600）"},
    "kwork.py": {"number": "戻す控えの番号（history に出る。省くと 1 つ前）", "paths": "設計かフォルダ（省くと今のフォルダ）",
                 "step": "控えに付ける手順の名前"},
    "review.py": {"new": "新しい版の回路図・基板・フォルダ", "old": "比べる前の版", "out": "報告を書くフォルダ"},
}
_add = argparse._ActionsContainer.add_argument


def _add_with_help(self, *args, **kw):
    action = _add(self, *args, **kw)
    if not action.option_strings and action.metavar is None and action.dest in NAME and (action.choices is None or action.dest == "what"):
        action.metavar = NAME[action.dest]
    if action.help is None:
        own = HELP_OF.get(os.path.basename(sys.argv[0] or ""), {})
        action.help = own.get(action.dest) or HELP.get(action.dest)
    return action


argparse._ActionsContainer.add_argument = _add_with_help


# 道具の中で受けなかった読み書きの失敗(書けない場所・読めないファイル・UTF-8 でないファイル): Traceback でなく一言と
# 終了コード(2 = 入力を読めない、4 = 書けない)。excepthook は終了コードを変えられないので、いちばん最後に走る
# atexit(この下)で変える。出力先が先に閉じた(kicad-plus drc … | head)ときは黙って終わる
_code = None


def _close_quietly():
    try:
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except (OSError, ValueError, AttributeError):
        pass
    if _code is not None:
        sys.stderr.flush()
        os._exit(_code)


_hook = sys.excepthook


def _on_error(kind, value, trace):
    global _code
    if issubclass(kind, BrokenPipeError):
        return
    if issubclass(kind, OSError) and value.errno is not None and not os.environ.get("KICAD_PLUS_TRACEBACK"):
        text, _code = oserr.explain(value)
        sys.stderr.write(text + "\n")
        return
    if kind.__name__ == "Broken" and not os.environ.get("KICAD_PLUS_TRACEBACK"):  # (sx.Broken)
        _code = 2
        sys.stderr.write(f"読めない: {value}\n")
        return
    if issubclass(kind, UnicodeDecodeError) and not os.environ.get("KICAD_PLUS_TRACEBACK"):
        _code = 2
        sys.stderr.write("読めない: UTF-8 の文字のファイルではない(別の形式のファイルを渡していないか確かめる)\n")
        return
    _hook(kind, value, trace)


sys.excepthook = _on_error
atexit.register(_close_quietly)
