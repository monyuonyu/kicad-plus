"""Windows の画面の確かめ（GitHub の使い捨ての Windows で動かす。人の PC では動かさない）。
使い方: python windows_gui.py <展開した KiCad の場所> <試験のファイルの場所> <画像を置く場所>
見る物: 起動して落ちない・誤りの窓が出ない・外から書き換えた基板と回路図がその場で映る。画像は人が見る。
"""
import ctypes, json, os, pathlib, re, shutil, subprocess, sys, time
from ctypes import wintypes
from PIL import ImageChops, ImageGrab

root, data, out = (pathlib.Path(a).resolve() for a in sys.argv[1:4])
u = ctypes.windll.user32
u.SetProcessDPIAware()
out.mkdir(parents=True, exist_ok=True)
bin_ = next(root.rglob("pcbnew.exe")).parent
work = pathlib.Path(os.environ["RUNNER_TEMP"]) / "試験 work"
shutil.copytree(data, work, dirs_exist_ok=True)
conf = pathlib.Path(os.environ["APPDATA"]) / "kicad" / "10.0"
bad = 0


def say(name, good, info=""):
    global bad
    print(("OK  " if good else "NG  ") + name + (f"（{info}）" if info else ""), flush=True)
    bad += not good


def windows(pid):
    """そのプログラムの、見えている窓: [(番号, 題名, 種類)]"""
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u.IsWindowVisible(h):
            t, c = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(100)
            u.GetWindowTextW(h, t, 300)
            u.GetClassNameW(h, c, 100)
            if t.value:
                found.append((h, t.value, c.value))
        return True

    u.EnumWindows(each, 0)
    return found


def shot(name):
    im = ImageGrab.grab()
    im.save(out / f"{name}.png")
    return im


def keys(*codes):
    for c in codes:
        u.keybd_event(c, 0, 0, 0)
    for c in reversed(codes):
        u.keybd_event(c, 0, 2, 0)
    time.sleep(0.5)


def start(app, *files, wait=90, settle=8):
    p = subprocess.Popen([str(bin_ / app), *map(str, files)], cwd=work)
    t0 = time.time()
    while time.time() - t0 < wait and p.poll() is None and not windows(p.pid):
        time.sleep(0.5)
    print(f"    {app}: 最初の窓まで {time.time() - t0:.1f} 秒", flush=True)
    time.sleep(settle)
    return p


def alive(name, p):
    w = windows(p.pid)
    wrong = [t for _, t, _ in w if re.search(r"error|エラー|assert|警告", t, re.I)]
    say(f"{name}: 落ちず、誤りの窓が無い", p.poll() is None and not wrong and bool(w), " / ".join(t for _, t, _ in w)[:200] or f"終了コード {p.poll()}")


def stop(p):
    if p.poll() is None:
        p.kill()
    p.wait()
    time.sleep(1)


def front(p):
    for h, _, _ in windows(p.pid)[:1]:
        u.ShowWindow(h, 3)
        u.SetForegroundWindow(h)
    time.sleep(1.5)


def moved(path, kind, by):
    """kind の部品の置き場所 (at x y …) を、1 つだけ by ミリ右へ動かして書く"""
    s = path.read_text(encoding="utf-8")
    m = next(m for m in re.finditer(r"\n\t\(" + kind + r"[ \n]", s) if "(at " in s[m.end():m.end() + 400])
    k = re.compile(r"\(at (-?[\d.]+)").search(s, m.end())
    path.write_text(s[:k.start(1)] + f"{float(k.group(1)) + by:g}" + s[k.end(1):], encoding="utf-8", newline="\n")


def button(h, *names):
    """窓の中の、その名前のボタンを押す"""
    hit = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(c, _):
        t = ctypes.create_unicode_buffer(200)
        u.GetWindowTextW(c, t, 200)
        if t.value.replace("&", "").split("(")[0].strip(" ><") in names and u.IsWindowEnabled(c) and u.IsWindowVisible(c):
            hit.append((c, t.value))
        return True

    u.EnumChildWindows(h, each, 0)
    if hit:
        u.PostMessageW(hit[0][0], 0xF5, 0, 0)
    return hit[0][1] if hit else ""


def guide(name, p):
    """始めの案内を、初めての人と同じように「次へ」で最後まで進める"""
    pressed = []
    for n in range(1, 9):
        w = [x for x in windows(p.pid) if re.search("Setup|セットアップ|設定|始め|はじめ", x[1])]
        if not w:
            break
        shot(f"1-{name}-{n}")
        t = button(w[0][0], "Next", "Finish", "次へ", "完了", "終了")
        pressed.append(t)
        if not t:
            break
        time.sleep(2.5)
    time.sleep(10)
    left = [t for _, t, _ in windows(p.pid)]
    say(f"{name}: 案内を終えて、本体の窓が出る", bool(pressed) and all(pressed) and len(pressed) < 8 and bool(left), " → ".join(pressed) + " ⇒ " + " / ".join(left))
    shot(f"1-{name}-終わり")


# 1. 初めての起動: 始めの案内（英語の Windows）。続けて、言葉だけ日本語にして、もう一度
for old in conf.parent.glob("*"):
    shutil.rmtree(old, ignore_errors=True)
p = start("kicad.exe", settle=6)
guide("案内（英語）", p)
alive("初めての起動", p)
stop(p)
print("    設定:", [str(f.relative_to(conf.parent)) for f in conf.parent.rglob("*") if f.is_file()], flush=True)
common = conf / "kicad_common.json"
j = json.loads(common.read_text(encoding="utf-8")) if common.exists() else {}
j.setdefault("graphics", {})["canvas_type"] = 2  # OpenGL の無い機械なので、描き方は Cairo
j.setdefault("system", {})["language"] = "日本語"
conf.mkdir(parents=True, exist_ok=True)
common.write_text(json.dumps({"graphics": j["graphics"], "system": {"language": "日本語"}}, ensure_ascii=False), encoding="utf-8")
for f in conf.glob("*-lib-table"):
    f.unlink()
p = start("kicad.exe", settle=6)
guide("案内（日本語）", p)
alive("日本語の起動", p)
table = conf / "sym-lib-table"
say("内蔵のライブラリの表を使っている", table.exists() and "TEMPLATE_DIR" in table.read_text(encoding="utf-8"), table.read_text(encoding="utf-8")[:200] if table.exists() else "表が無い")
stop(p)

# 2. プロジェクトの画面と、2 つのエディター
p = start("kicad.exe", work / "usbled.kicad_pro", settle=12)
front(p)
shot("2-プロジェクト")
alive("プロジェクトの画面", p)
for name, key in (("シンボルエディター", 0x4C), ("フットプリントエディター", 0x46)):  # Ctrl+L・Ctrl+F
    front(p)
    before = {h for h, _, _ in windows(p.pid)}
    keys(0x11, key)
    for _ in range(60):
        new = [w for w in windows(p.pid) if w[0] not in before]
        if new:
            break
        time.sleep(1)
    time.sleep(10)
    shot(f"3-{name}")
    alive(name, p)
    say(f"{name}: 開いた", bool(new), new[0][1] if new else "")
    say(f"{name}: 題名が日本語", bool(new) and bool(re.search("[ぁ-んァ-ヶ一-龠]", new[0][1])))
    for h, _, _ in new:
        u.PostMessageW(h, 0x10, 0, 0)
    time.sleep(2)
stop(p)

# 3. 開いている間に、ほかのプログラムが書き換える
for app, file, kind, by in (("pcbnew.exe", "usbled.kicad_pcb", "footprint", 6), ("eeschema.exe", "usbled.kicad_sch", "symbol", 12.7)):
    p = start(app, work / file, settle=14)
    front(p)
    a = shot(f"4-{app[:-4]}-前")
    alive(app, p)
    moved(work / file, kind, by)
    time.sleep(7)
    b = shot(f"5-{app[:-4]}-書き換えたあと")
    box = ImageChops.difference(a.convert("L"), b.convert("L")).point(lambda v: 255 * (v > 40)).getbbox()
    say(f"{app}: 外からの書き換えが、その場で映る", bool(box) and (box[2] - box[0]) * (box[3] - box[1]) > 400, str(box))
    alive(f"{app}（書き換えたあと）", p)
    stop(p)

print("全部 OK" if not bad else f"NG {bad} 件")
sys.exit(bool(bad))
