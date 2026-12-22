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


# 出力先が先に閉じた(kicad-plus drc … | head): Traceback を出さず、黙って終わる(後始末の finally は済んでいる)
def _close_quietly():
    try:
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except (OSError, ValueError, AttributeError):
        pass


_hook = sys.excepthook


def _on_error(kind, value, trace):
    if not issubclass(kind, BrokenPipeError):
        _hook(kind, value, trace)


sys.excepthook = _on_error
atexit.register(_close_quietly)
