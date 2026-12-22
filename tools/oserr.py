"""読み書きの失敗を、日本語の一言と終了コードに（道具の共通部分。jaargs が最後の受け皿に使う）"""
import errno
import os
import re
from pathlib import Path

WORDS = {errno.EACCES: "権限が無い", errno.EPERM: "権限が無い", errno.ENOENT: "フォルダかファイルが無い",
         errno.EISDIR: "同じ名前のフォルダがある", errno.ENOTDIR: "途中の道筋がフォルダでない",
         errno.ENOSPC: "ディスクに空きが無い", errno.EROFS: "読むだけの場所", errno.EDQUOT: "割り当てを使い切った",
         errno.ENAMETOOLONG: "名前が長すぎる", errno.EEXIST: "同じ名前の物がもうある", errno.EINVAL: "使えない名前",
         errno.EBUSY: "ほかで使っている", errno.EIO: "ディスクの読み書きの失敗"}


def why(e):
    """OSError のわけ（訳の無い物は OS の文のまま）"""
    return WORDS.get(getattr(e, "errno", None)) or getattr(e, "strerror", None) or str(e)


def _blocked(path):
    """読めないファイル（入力）か。書く先の失敗と分けて、終了コードを 2 にする"""
    try:
        return Path(path).is_file() and not os.access(path, os.R_OK)
    except OSError:
        return False


def explain(e):
    """(文, 終了コード)。2 = 入力を読めない、4 = 出力を書けない"""
    name = e.filename2 or e.filename
    if name is None:
        return f"読み書きできない（{why(e)}）", 4
    name = os.fsdecode(name) if isinstance(name, (str, bytes, os.PathLike)) else str(name)
    if _blocked(name):
        return f"読めない: {name}（読む{why(e)}）" if e.errno == errno.EACCES else f"読めない: {name}（{why(e)}）", 2
    parent = os.path.dirname(os.path.abspath(name))
    if e.errno == errno.ENOENT and os.path.isdir(parent):
        return f"ファイルが無い: {name}", 2
    return f"書けない: {name}（{why(e)}）", 4


CLI = ((r"Failed to load (?:schematic|board)(?: file)?\.?$", "KiCad で読めない(中身が途中で切れているか、別の形式。権限も確かめる)"),
       (r"(?:Failed to load board: )?Unable to open (.+) for reading\.?", r"読む権限が無いか、ファイルが無い: \1"),
       (r"(?:Failed to load board: )?Expecting '+(.+?)'+ in '.*', line (\d+), offset \d+\.?", r"KiCad で読めない: \2 行目に \1 が要る(中身が途中で切れているか、書き間違い)"),
       (r"(?:Failed to load board: )?Unexpected '+(.+?)'+ in '.*', line (\d+), offset \d+\.?", r"KiCad で読めない: \2 行目に余計な \1 がある(中身が途中で切れているか、書き間違い)"),
       (r"(?:Failed to load board: )?Unknown token '+(.+?)'+ in '.*', line (\d+), offset \d+\.?", r"KiCad で読めない: \2 行目の「\1」を知らない(別の形式か、書き間違い)"),
       (r"end of input", "ファイルの終わり"),
       (r"Failed to load board: ", "KiCad で読めない: "),
       (r"Schematic file does not exist or is not accessible", "回路図が無いか、読めない"),
       (r"Board file does not exist or is not accessible", "基板が無いか、読めない"))


def cli(text):
    """kicad-cli の出力のうち、よく出る失敗の文を日本語に(ほかはそのまま)"""
    out = []
    for line in str(text).strip().splitlines():
        for pat, ja in CLI:
            line = re.sub(pat, ja, line)
        if line and line not in out:
            out.append(line)
    return "\n".join(out)
