#!/bin/bash
# kicad-route の回帰試験: 同じ手順を流し、結線・DRC・配線の量を基準(baseline/)と比べる
# 試験用の基板は KiCad 8.0.9 付属のデモ demos/pic_programmer（in.kicad_pcb）。
# 回路図の試験は同じく demos/interf_u（sch/）。
# このリポジトリの場所(道具と試験を探す)と、修正版 KiCad をビルドした場所
KICAD_LOCAL_HOME=${KICAD_LOCAL_HOME:-$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)}
# 配布版は同梱の build/、ソースから作ったときは ~/src/build-10.0.6
[ -z "$KICAD_LOCAL_BUILD" ] && [ -d "$KICAD_LOCAL_HOME/build" ] && KICAD_LOCAL_BUILD=$KICAD_LOCAL_HOME/build
KICAD_LOCAL_BUILD=${KICAD_LOCAL_BUILD:-$HOME/src/build-10.0.6}
export KICAD_LOCAL_HOME KICAD_LOCAL_BUILD
# 文字コードが UTF-8 でない環境（LANG が無い docker など）では、日本語の文字列を扱うところで落ちる（kicad_route ほか）ので UTF-8 に
case "$(locale charmap 2>/dev/null)" in UTF-8) ;; *) export LC_ALL=C.UTF-8 ;; esac
export PATH="$KICAD_LOCAL_HOME/bin:$PATH"   # ほかの入口(kicad-python など)を名前で呼ぶ
cd "$(dirname "$0")"
K=kicad-route   # 入口を通す（ビルドの qa/tools/pns/kicad_route を、ロックの後片付けつきで呼ぶ）
mkdir -p now
run() { # 入力 出力 手順
  $K "$1" "now/$2" "$3" > "now/$2.log" 2>&1
  cp in.kicad_pro "now/${2%.kicad_pcb}.kicad_pro"
  kicad-cli-plus pcb drc --schematic-parity -o "now/$2.rpt" "now/$2" >/dev/null 2>&1
}
# DRC も改良版の kicad-cli-plus で（前はシステムの kicad-cli で、本家の KiCad が無い機械では報告が出ず落ちた）
kicad-cli-plus pcb drc --schematic-parity -o now/in.rpt in.kicad_pcb >/dev/null 2>&1   # 元の基板にもともとある違反
run in.kicad_pcb out_v2.kicad_pcb steps/steps_v2.txt
run in.kicad_pcb out_guided.kicad_pcb steps/steps_guided.txt
run now/out_v2.kicad_pcb out_v3.kicad_pcb steps/steps_v3.txt
run now/out_guided.kicad_pcb out_drag.kicad_pcb steps/steps_drag.txt
run now/out_guided.kicad_pcb out_findspace.kicad_pcb steps/steps_findspace.txt
python3 - <<'PY'
import re,os
def summary(pcb):
    s=open(pcb).read()
    segs=re.findall(r'\(segment\s+\(start ([-\d.]+) ([-\d.]+)\)\s+\(end ([-\d.]+) ([-\d.]+)\)',s)
    L=sum(((float(a)-float(c))**2+(float(b)-float(d))**2)**.5 for a,b,c,d in segs)
    return len(segs), len(re.findall(r"\(via\s",s)), round(L,1)   # 「(viasonmask」（印刷の設定）は数えない
def cats(rpt): return set(re.findall(r'^\[(\w+)\]',open(rpt).read(),re.M))
def unconn(rpt):
    m=re.search(r'Found (\d+) unconnected',open(rpt).read()); return m.group(1) if m else "?"
pre=cats("now/in.rpt")          # 元からある種類(ライブラリ差分・ベタの細い接続など)は数えない
ok=True
for f in ("out_v2","out_guided","out_v3","out_drag","out_findspace"):
    b=summary(f"baseline/{f}.kicad_pcb") if os.path.exists(f"baseline/{f}.kicad_pcb") else None
    n=summary(f"now/{f}.kicad_pcb"); rpt=f"now/{f}.kicad_pcb.rpt"
    bad=sorted(c for c in cats(rpt)-pre if c!="unconnected_items")
    un=unconn(rpt)
    log=open(f"now/{f}.kicad_pcb.log").read(); res=re.search(r"結果: .*",log)
    print(f"{f:13s} 線分/ビア/長さ 基準{b} → 今{n}  未配線{un}  DRC違反{bad or 'なし'}")
    print(f"              {res.group(0) if res else 'ログなし'}")
    if bad or un not in ("0",): ok=False
print("判定:", "OK(DRC違反なし・未配線なし)" if ok else "NG")
raise SystemExit(0 if ok else 1)
PY
route_rc=$?

# ---- 道具の動作確認(スモークテスト) ----
echo "--- 道具の動作確認"
fails=0
chk() { if eval "$2" >/dev/null 2>&1; then echo "  OK  $1"; else echo "  NG  $1"; fails=$((fails+1)); fi; }
# 本家の KiCad の部品ライブラリ（記号・フットプリント・3D モデル）が要る試験は、無ければ理由を言って飛ばす（NG にしない）。
# 改良版は部品ライブラリを同梱しない。入口（kicad-cli-plus ほか）は /usr/share/kicad の symbols・footprints・3dmodels を使う
LIBS=/usr/share/kicad
have_libs=""
[ -f "$LIBS/symbols/Device.kicad_sym" ] && [ -f "$LIBS/symbols/power.kicad_sym" ] && [ -d "$LIBS/footprints/Resistor_SMD.pretty" ] \
  && [ -d "$LIBS/3dmodels/Resistor_SMD.3dshapes" ] && have_libs=1
skips=0
skip() { echo "  --  $1: $2。飛ばした"; skips=$((skips+1)); }
chk_lib() {  # $1 名前 $2 試験 $3 ライブラリの何を使うか
  if [ -n "$have_libs" ]; then chk "$1" "$2"
  else skip "$1" "本家の KiCad の部品ライブラリ（$LIBS の ${3:-symbols・footprints・3dmodels}）が要る。無い"; fi
}
[ -n "$have_libs" ] || echo "  （本家の KiCad の部品ライブラリが無い: それを使う試験は -- で飛ばす。全部を確かめるには同じ系列の本家の KiCad を入れる）"
chk "SWIG 修正(部品・配線の Remove 後も一覧が使える)" "kicad-python tests/swigfix_test.py | grep -q 保存OK"
chk "kicad-cli-plus pcb drc(JSON に位置)" "kicad-cli-plus pcb drc --format json -o now/t.json in.kicad_pcb && grep -q '\"pos\"' now/t.json"
chk "kicad-cli-plus pcb export stats" "kicad-cli-plus pcb export stats -o now/s.txt in.kicad_pcb && grep -q -E '(Through hole|スルーホール): 238' now/s.txt"
chk "kicad-cli-plus pcb render" "kicad-cli-plus pcb render --rotate -45,0,45 -w 400 -h 300 -o now/r.png in.kicad_pcb && test -s now/r.png"
chk "kicad-gerber diff(同じファイルは差なし)" "mkdir -p now/g && kicad-cli-plus pcb export gerbers --layers F.Cu -o now/g/ in.kicad_pcb && kicad-gerber diff now/g/in-top_layer.gtl now/g/in-top_layer.gtl"
chk "kicad-plus review(基板だけでも ERC/DRC/3D のまとめが出る)" "kicad-plus review in.kicad_pcb --out now/review >/dev/null; grep -q '| DRC |' now/review/報告.md"
# ERC は元の回路図と同じ件数なら OK（KiCad 10 はデモの回路図にもともと指摘を出すため、0 件は求めない）
# 部品ライブラリの一覧（グローバルの sym-lib-table・fp-lib-table）が要る。無いと差し込んだ部品の分だけ
# 「フットプリントが見つからない」が増える。
# 比べるのは要確認の件数だけ（「参考」のライブラリの指摘は、グローバルのライブラリ表の有無で変わる）
sch_erc_before=$(python3 -c "import sys,pathlib,tempfile; sys.path.insert(0,'$KICAD_LOCAL_HOME/tools'); import review; print(review.erc(pathlib.Path('sch/interf_u.kicad_sch'), pathlib.Path(tempfile.mkdtemp()))[0].split('、')[0])" 2>/dev/null)
[ -n "$sch_erc_before" ] || sch_erc_before="(元の回路図の ERC を取れない)"
# 書き出す先にも、元のプロジェクトの部品ライブラリ表（sym-lib-table など）と .kicad_pro を置く。
# 無いと、プロジェクトのライブラリ（interf_u_schlib）が見つからないという指摘が増える（KiCad 8 で見つけた）
mkdir -p now/schx && cp sch/sym-lib-table sch/fp-lib-table sch/*.kicad_sym now/schx/ && cp sch/interf_u.kicad_pro now/schx/sch_out.kicad_pro
chk_lib "kicad-plus sch(直列挿入で接続が 1 本増え、ERC は増えない)" "printf 'insert R99 1k Device:R at R4.1\n' | kicad-plus sch sch/interf_u.kicad_sch now/schx/sch_out.kicad_sch - > now/sch.log; grep -q '新しいネット \*\*Net-(D1-A)\*\*: D1.2 R99.2' now/sch.log && grep -qF -- \"--- ERC: $sch_erc_before\" now/sch.log" "symbols の Device:R"
chk "基板の寄生インダクタンス(R10.2→C5.1 が 3.32nH)" "kicad-python $KICAD_LOCAL_HOME/tools/ksim/pcbpar.py in.kicad_pcb 'Net-(C5-Pad1)' R10.2 | grep -q 'C5.1 *L   3.32'"
# 厳しい DRC: R10.1 のネットを外した基板で、ネットの無いパッドと、デモにもともとある細い配線(VCC_PIC 0.35mm)を見つけ、終了コード 1
python3 - <<'PY'
import sys; sys.path.insert(0, "../tools"); import sx
b = sx.parse(open("in.kicad_pcb").read())
for fp in sx.find(b, "footprint"):
    if str(sx.prop(fp, "Reference")[2]) == "R10":
        for p in sx.find(fp, "pad"):
            if str(p[1]) == "1":
                p[:] = [e for e in p if not (isinstance(e, list) and e and e[0] == "net")]
open("now/netless.kicad_pcb", "w").write(sx.dump(b) + "\n")
PY
cp in.kicad_pro now/netless.kicad_pro
chk "kicad-plus drc --strict(ネットの無いパッドと、ネットクラスより細い配線を見つける)" "kicad-plus drc now/netless.kicad_pcb --strict --json > now/strict.json; test \$? -eq 1 && python3 -c \"import json; d=json.load(open('now/strict.json')); k={(s['kind'], s.get('ref',''), s.get('pad',''), s.get('net','')) for s in d['strict']}; assert ('netless_pad','R10','1','') in k; assert any(x[0]=='narrow_track' and x[3]=='/pic_sockets/VCC_PIC' for x in k)\""
# DRC の JSON: KiCad の日本語の翻訳(kicad.mo)があれば、英語の description の横に日本語の「説明」(英語の環境でも)
if [ -f "$KICAD_LOCAL_BUILD/translation/ja/kicad.mo" ] || [ -f /usr/share/kicad/internat/ja/kicad.mo ]; then
chk "kicad-plus drc --json: description の横に日本語の「説明」(KiCad の翻訳から)" "LC_ALL=C.UTF-8 LANG=C.UTF-8 kicad-plus drc in.kicad_pcb --json > now/drc_ja.json; python3 -c \"import json; d=json.load(open('now/drc_ja.json')); v=d['violations'][0]; assert v['description'] and not v['説明'].isascii(), v\""
else
  skip "kicad-plus drc --json の日本語の「説明」" "KiCad の日本語の翻訳(<ビルド>/translation/ja/kicad.mo か本家の KiCad のもの)が無い"
fi
# 引けない理由: 配線禁止の区域で塞いだ組を「すべての層をキープアウトが塞いでいる」と見分ける
kicad-python tests/make_keepout.py in.kicad_pcb now/keepout.kicad_pcb >/dev/null 2>&1; cp in.kicad_pro now/keepout.kicad_pro
chk "kicad-plus why(キープアウトが塞いでいると見分ける)" "kicad-plus why now/keepout.kicad_pcb --json > now/why.json; test \$? -eq 1 && python3 -c \"import json; d=json.load(open('now/why.json')); r=d['diagnosed'][0]; assert r['net']=='Net-(C5-Pad1)' and r['main_cause']==['keepout'], r\""
chk "kicad-plus view(注釈つきの画像。未配線とキープアウトの基板で印が付く)" "kicad-plus view now/keepout.kicad_pcb -o now/view.png --drc --ref --net 'Net-(C5-Pad1)' --json > now/view.json && test -s now/view.png && python3 -c \"import json; d=json.load(open('now/view.json')); assert any(m['type']=='unconnected_items' for m in d['marks'])\""
chk "kicad-plus erc --json(要確認があれば終了コード 1)" "kicad-plus erc sch/interf_u.kicad_sch --json > now/erc.json; rc=\$?; python3 -c \"import json,sys; d=json.load(open('now/erc.json')); sys.exit(0 if (rc:=int('\$rc'))==(0 if d['ok'] else 1) else 1)\""
# 全体の自動配線（Freerouting が要る。無ければ飛ばす）: 配線を 1 本消した基板を引き直して未配線 0
# 配布版に同梱したもの（<build>/freerouting）なら --jar を付けず、kicad-plus autoroute が自分で見つけることも確かめる
fr_jar=""
fr_opt=""
if [ -z "${FREEROUTING_JAR:-}" ] && [ -f "$KICAD_LOCAL_BUILD/freerouting/freerouting.jar" ]; then
  fr_jar=$KICAD_LOCAL_BUILD/freerouting/freerouting.jar
fi
for c in "$fr_jar" "${FREEROUTING_JAR:-}" ~/.local/share/kicad-ja-plus/freerouting.jar ~/.local/share/freerouting/freerouting.jar ~/cad-mcp-lab/tools/freerouting/freerouting-2.4.1.jar; do
  [ -n "$c" ] && [ -f "$c" ] && { fr_jar=$c; break; }
done
[ -n "$fr_jar" ] && [ "$fr_jar" != "$KICAD_LOCAL_BUILD/freerouting/freerouting.jar" ] && fr_opt="--jar $fr_jar"
if [ -n "$fr_jar" ]; then
  kicad-python -c "import pcbnew,sys; b=pcbnew.LoadBoard('now/keepout.kicad_pcb'); [b.Remove(z) for z in list(b.Zones()) if z.GetIsRuleArea()]; b.Save('now/unrouted.kicad_pcb')" >/dev/null 2>&1
  cp in.kicad_pro now/unrouted.kicad_pro
  chk "kicad-plus autoroute(未配線 1 → 0、新しい違反なし)" "kicad-plus autoroute now/unrouted.kicad_pcb now/autorouted.kicad_pcb $fr_opt --passes 5 --timeout 300 --json > now/autoroute.json && python3 -c \"import json; d=json.load(open('now/autoroute.json')); assert d['unconnected_before']==1 and d['unconnected_after']==0 and not d['new_violations'], d\""
else
  echo "  --  kicad-plus autoroute: Freerouting が無いので飛ばした（FREEROUTING_JAR で指定できる）"
fi
# 仕上げ: ベタと外形を消した基板に、外形 → GND のベタ → スティッチングビア。未配線 0、クリアランス・穴の違反なし
kicad-python -c "import pcbnew; b=pcbnew.LoadBoard('in.kicad_pcb'); [b.Remove(z) for z in list(b.Zones())]; [b.Remove(d) for d in list(b.GetDrawings()) if d.GetLayer()==pcbnew.Edge_Cuts]; b.Save('now/bare.kicad_pcb')" >/dev/null 2>&1
cp in.kicad_pro now/bare.kicad_pro
chk "kicad-plus finish(外形 → ベタ → スティッチングビア。未配線 0、違反なし)" "kicad-plus finish outline now/bare.kicad_pcb now/fin1.kicad_pcb --round 2 >/dev/null && kicad-plus finish zone now/fin1.kicad_pcb now/fin2.kicad_pcb --net GND >/dev/null && kicad-plus finish stitch now/fin2.kicad_pcb now/fin3.kicad_pcb --net GND --pitch 6 --json > now/stitch.json; kicad-plus drc now/fin3.kicad_pcb --json > now/fin3.json; python3 -c \"import json; s=json.load(open('now/stitch.json')); d=json.load(open('now/fin3.json')); bad={v['type'] for v in d['violations']} & {'clearance','hole_to_hole','hole_clearance','via_diameter','drill_out_of_range','shorting_items'}; assert s['placed']>100 and not d['unconnected_items'] and not bad, (s, bad)\""
# 途中の基板を散らさない（現場のレポート 2026-12-09 の KiCad 1）: 出力を省くと上書きし、前の版は .kicad-plus/backup/ に。
# プロジェクトのフォルダの基板は 1 つのまま、undo で 1 段前（silkfix の前）に戻り、clean で作業用フォルダが消える
inplace_flow() {
  local d=now/inplace
  rm -rf $d && mkdir -p $d && cp now/bare.kicad_pcb now/bare.kicad_pro $d/ || return 1
  kicad-plus finish outline $d/bare.kicad_pcb --round 2 >/dev/null || return 1
  kicad-plus finish zone $d/bare.kicad_pcb --net GND >/dev/null || return 1
  printf 'info R10\n' | kicad-plus route $d/bare.kicad_pcb - >/dev/null 2>&1 || return 1
  kicad-plus silkfix $d/bare.kicad_pcb R10 >/dev/null || return 1
  [ "$(ls $d/.kicad-plus/backup/*.kicad_pcb | wc -l)" -eq 4 ] || return 1
  [ "$(ls $d/*.kicad_pcb | wc -l)" -eq 1 ] || return 1
  grep -qx '\*' $d/.kicad-plus/.gitignore || return 1
  grep -q Edge.Cuts $d/.kicad-plus/backup/bare.002-zone.kicad_pcb || return 1   # 2 段目の控えは外形のあと
  cp $d/.kicad-plus/backup/bare.004-silkfix.kicad_pcb $d/expect.tmp
  kicad-plus undo $d/bare.kicad_pcb >/dev/null && cmp -s $d/bare.kicad_pcb $d/expect.tmp || return 1
  [ "$(kicad-plus history $d/bare.kicad_pcb | grep -c '\.kicad_pcb$')" -eq 3 ] || return 1
  kicad-plus clean $d >/dev/null && [ ! -e $d/.kicad-plus ]
}
chk "段ごとの上書き(finish・route・silkfix の出力を省く。控えは .kicad-plus/backup/、基板は 1 つ)、undo・history・clean" "inplace_flow"
# silkfix の読み込み（試用のレポート: 読めない基板で 'NoneType' … GetBoardEdgesBoundingBox で落ちた）: 名前が .kicad_pcb で
# 終わらなくても中身で読む（kicad-route と同じ）。読めない基板・無い部品番号は理由の 1 行と終了コード（Traceback なし）
silkfix_load() {
  local d=now/silkload
  rm -rf $d && mkdir -p $d && cp in.kicad_pcb $d/a.kicad_pcb.orig || return 1
  kicad-plus silkfix $d/a.kicad_pcb.orig $d/a.kicad_pcb R10 > $d/ok.log 2>&1 || return 1
  grep -q 'R10: ' $d/ok.log && test -s $d/a.kicad_pcb || return 1
  printf '\xef\xbb\xbf' | cat - in.kicad_pcb > $d/bom.kicad_pcb
  kicad-plus silkfix $d/bom.kicad_pcb R10 > $d/bom.log 2>&1; [ $? -eq 2 ] && grep -q BOM $d/bom.log && ! grep -q Traceback $d/bom.log || return 1
  kicad-plus silkfix $d/a.kicad_pcb ZZ9 > $d/zz.log 2>&1; [ $? -eq 1 ] && grep -q 'ZZ9: 基板に無い' $d/zz.log && ! grep -q Traceback $d/zz.log || return 1
  kicad-plus silkfix $d/a.kicad_pcb > $d/none.log 2>&1; [ $? -eq 2 ] && ! grep -q Traceback $d/none.log
}
chk "kicad-plus silkfix: 名前が .kicad_pcb でない基板も読む、読めない基板・無い部品番号・部品番号なしは理由と終了コード" "silkfix_load"
chk "kicad-plus lint(デモ回路図は要確認 0 件)" "kicad-plus lint sch/interf_u.kicad_sch | grep -q '要確認'"
# 3D モデル: 標準のライブラリにモデルの無い JST VH 横型 2 つを見つけ、--placeholder-boxes で STEP に箱が 2 つ増える（J2 は欄 Height=9.5）
kicad-python tests/make_vh.py now/vh.kicad_pcb >/dev/null 2>&1
chk_lib "kicad-plus models(モデルの無い J1・J2 を見つけ、終了コード 1)" "kicad-plus models now/vh.kicad_pcb --json > now/vh_models.json; test \$? -eq 1 && python3 -c \"import json; d=json.load(open('now/vh_models.json')); assert sorted(r['ref'] for r in d['missing'])==['J1','J2'], d\"" "3dmodels"
chk_lib "kicad-plus step --placeholder-boxes(箱の分だけ立体が 2 つ増え、J2 の高さは欄の 9.5mm)" "kicad-plus step now/vh.kicad_pcb now/vh.step > now/vh_step.log 2>&1 && kicad-plus step now/vh.kicad_pcb now/vhb.step --placeholder-boxes > now/vhb_step.log 2>&1 && test \$(grep -c MANIFOLD_SOLID_BREP now/vhb.step) -eq \$((\$(grep -c MANIFOLD_SOLID_BREP now/vh.step)+2)) && grep -q 'J2 .*×9.5 mm' now/vhb_step.log" "3dmodels"
chk "kicad-plus render(視点をカンマで並べて 3 枚、視点ごとの時間)" "kicad-plus render now/vh.kicad_pcb top,bottom,iso now/vhr.png --placeholder-boxes -w 320 -h 240 > now/vhr.log 2>&1 && test -s now/vhr_top.png && test -s now/vhr_bottom.png && test -s now/vhr_iso.png && grep -q '合計 .* 秒(3 枚)' now/vhr.log"
# 3D モデルの割り当て表（現場のレポート 2026-12-09 の KiCad 2）: J1 は品番で 3d/ から、J2 は部品番号で。
# models --all / lint の一覧に「割り当て」、step は箱でなくメーカーの STEP（の代わり）を使い、無いファイルは「見つからない」
rm -rf now/vhmap && mkdir -p now/vhmap && cp now/vh.kicad_pcb now/vhmap/ && kicad-python tests/make_3dmap.py now/vhmap >/dev/null 2>&1
chk_lib "kicad-plus models --all(割り当て表で J1 は品番・J2 は部品番号、R1 はあり。終了コード 0)" "kicad-plus models now/vhmap/vh.kicad_pcb --all --json > now/vhmap/all.json && python3 -c \"import json; d={r['ref']:r for r in json.load(open('now/vhmap/all.json'))['components']}; assert d['J1']['label']=='割り当て' and d['J1']['mapped']['by']=='dirs' and d['J2']['mapped']['by']=='ref' and d['R1']['label']=='あり', d\""
chk_lib "kicad-plus lint --pcb(部品ごとの 3D モデルの一覧)" "kicad-plus lint sch/interf_u.kicad_sch --pcb now/vhmap/vh.kicad_pcb > now/vhmap/lint.txt && grep -q '割り当て 2、あり 1' now/vhmap/lint.txt && grep -q 'あり(1): R1' now/vhmap/lint.txt"
chk_lib "kicad-plus step(割り当て表の STEP を先に使う。--placeholder-boxes の箱は作らない)" "kicad-plus step now/vhmap/vh.kicad_pcb now/vhmap/vh.step --placeholder-boxes > now/vhmap/step.log 2>&1 && grep -q vendor_j1 now/vhmap/vh.step && grep -q vendor_j2 now/vhmap/vh.step && ! grep -q '箱 J' now/vhmap/step.log"
chk_lib "kicad-plus models --assign -o(基板に \${KIPRJMOD}/3d/… で書く)" "kicad-plus models now/vhmap/vh.kicad_pcb --assign -o now/vhmap/assigned.kicad_pcb > /dev/null && grep -q 'KIPRJMOD}/3d/B2PS-VH_3D.step' now/vhmap/assigned.kicad_pcb && grep -q 'KIPRJMOD}/3d/j2.step' now/vhmap/assigned.kicad_pcb"
chk_lib "kicad-plus models: 割り当て表のファイルが無いと「見つからない」、終了コード 1" "printf '[ref]\\nJ2 = \"3d/nope.step\"\\n' > now/vhmap/3dmodels.toml; kicad-plus models now/vhmap/vh.kicad_pcb --all > now/vhmap/nf.txt; test \$? -eq 1 && grep -q '見つからない J2' now/vhmap/nf.txt"
# 合成の基板（tests/make_mech2.py。部品ライブラリを使わない）: 試用のレポートの step・mech・3dmodels.toml・差し込み空間
# U1 は .wrl だけ、U2 は隣に同じ名前の .step、U3 は ${KICAD8_3DMODEL_DIR} の .wrl で KICAD10_3DMODEL_DIR に .step、
# H1 取付穴・FID1・TP1・NT1・LOGO1 は胴体なし、J1〜J3 はコネクタ、U5 は割り当て表でわざと回して・ずらした
rm -rf now/m2 && kicad-python tests/make_mech2.py now/m2 > /dev/null 2>&1
M2ENV="env -u KICAD8_3DMODEL_DIR -u KISYS3DMOD KICAD10_3DMODEL_DIR=$PWD/now/m2/lib10"
chk "kicad-plus step: VRML を同じ名前の STEP（同じフォルダ・3D モデルのフォルダ）に差し替え、無ければ箱。書けたら終了コード 0" "$M2ENV kicad-plus step now/m2/m.kicad_pcb now/m2/a.step > now/m2/a.log 2>&1 && test \$(grep -c MANIFOLD_SOLID_BREP now/m2/a.step) -eq 7 && grep -q 'VRML の代わりに STEP: U2 .*同じフォルダ' now/m2/a.log && grep -q 'VRML の代わりに STEP: U3 .*3D モデルのフォルダ' now/m2/a.log && grep -q 'VRML だけ.*箱: U1 .*6.0×6.0×2.0 mm' now/m2/a.log && grep -q '胴体が抜けた: U4' now/m2/a.log"
chk "kicad-plus step --strict: 胴体の抜けた部品（U4・J2・J3）があれば書いたうえで終了コード 1" "$M2ENV kicad-plus step now/m2/m.kicad_pcb now/m2/s.step --strict > now/m2/s.log 2>&1; test \$? -eq 1 && test -s now/m2/s.step"
chk "kicad-plus step --placeholder-boxes: 取付穴・フィデューシャル・テストポイント・ネットタイは箱にしない（一覧に出す）" "$M2ENV kicad-plus step now/m2/m.kicad_pcb now/m2/b.step --placeholder-boxes > now/m2/b.log 2>&1 && test \$(grep -c MANIFOLD_SOLID_BREP now/m2/b.step) -eq 10 && grep -q '箱にしない.*H1 取付穴' now/m2/b.log && grep -q 'FID1 フィデューシャル' now/m2/b.log && grep -q 'TP1 テストポイント' now/m2/b.log && grep -q 'NT1 ネットタイ' now/m2/b.log && ! grep -q '箱: H1' now/m2/b.log && grep -q '箱: U4 .*×6.0 mm' now/m2/b.log"
chk "kicad-plus models --all: U1 は VRML だけ、H1 は胴体なし（取付穴）で「なし」に数えない" "$M2ENV kicad-plus models now/m2/m.kicad_pcb --all --json > now/m2/models.json; python3 -c \"import json; d={r['ref']:r for r in json.load(open('now/m2/models.json'))['components']}; assert d['U1']['vrml_only'] and not d['U2']['vrml_only'] and d['H1']['no_body']=='mounting_hole' and d['H1']['label']=='対象外' and d['FID1']['no_body']=='fiducial' and d['NT1']['no_body']=='net_tie' and d['U4']['label']=='なし', d\""
chk "kicad-plus mech export: 高さを 3D モデルから（STEP・VRML の代わりの STEP・VRML の座標・割り当て表）、出どころつき。胴体の無い部品は除く" "$M2ENV kicad-plus mech export now/m2/m.kicad_pcb --min-height 1 > now/m2/mech.log && python3 -c \"import json; d=json.load(open('now/m2/m.mech.json')); t={c['ref']:c for c in d['tall_components']}; f={k:(t[k]['height'],t[k]['height_from']) for k in t}; assert f=={'R1':(1.2,'model'),'U1':(2.0,'vrml'),'U2':(3.5,'model'),'U3':(4.2,'model'),'U4':(6.0,'field'),'U5':(2.5,'model')}, f; assert t['U2']['z']==[1.6,5.1] and 'sub.wrl' in t['U2']['height_source']; assert sorted(d['unknown_height'])==['J2','J3'], d['unknown_height']; assert {x['ref'] for x in d['no_body']}=={'H1','FID1','TP1','NT1'}, d['no_body']\" && grep -q '高さの出どころ' now/m2/mech.log"
chk "kicad-plus mech export --placeholder-boxes: 高さの分からないコネクタは既定の高さ（出どころ default）" "$M2ENV kicad-plus mech export now/m2/m.kicad_pcb -o now/m2/boxes.mech.json --placeholder-boxes --height 4 > /dev/null && python3 -c \"import json; d=json.load(open('now/m2/boxes.mech.json')); c={x['ref']:x for x in d['connectors']}; assert c['J3']['height']==4 and c['J3']['height_from']=='default' and not d['unknown_height'], d['unknown_height']\""
chk "kicad-plus mech export: コネクタの差し込み空間（XH 縦は上へ 9.8＋曲げ、PH 横は本体の前 -y へ、欄 MatingSpace=12+5 が勝つ）" "python3 -c \"import json; d=json.load(open('now/m2/m.mech.json')); c={x['ref']:x['mating_space'] for x in d['connectors']}; j1,j2,j3=c['J1'],c['J2'],c['J3']; assert j1['family']=='JST XH' and j1['direction']=='+z' and j1['z']==[1.6,21.4] and j1['confirmed'] and j1['approximate'], j1; assert j2['source']=='field MatingSpace' and (j2['length'],j2['bend'])==(12,5) and j2['z']==[1.6,18.6], j2; assert j3['family']=='JST PH' and j3['direction']=='-y' and abs(j3['bbox'][1]-(j3['bbox'][3]-10))<1e-6, j3\""
chk "kicad-plus mech export: mech.toml の [mating.ref] で上書き・none で無し" "printf '[mating.ref]\\nJ3 = { length = 20, bend = 5, direction = \"+x\" }\\nJ1 = \"none\"\\n' > now/m2/mech.toml && $M2ENV kicad-plus mech export now/m2/m.kicad_pcb -o now/m2/toml.mech.json > /dev/null; rm -f now/m2/mech.toml; python3 -c \"import json; d=json.load(open('now/m2/toml.mech.json')); c={x['ref']:x['mating_space'] for x in d['connectors']}; assert c['J1'] is None and c['J3']['direction']=='+x' and c['J3']['length']==20 and c['J3']['source']=='mech.toml [mating.ref]', c\""
chk "kicad-plus mech check-models: 割り当て表で回した・ずらした U5 だけに印（はみ出し・中心のずれ・90°）、終了コード 1" "$M2ENV kicad-plus mech check-models now/m2/m.kicad_pcb --json > now/m2/cm.json; test \$? -eq 1 && python3 -c \"import json; d=json.load(open('now/m2/cm.json')); assert d['flagged']==['U5'], d['flagged']; u={r['ref']:r for r in d['parts']}['U5']; assert set(u['flags'])>={'rotated','offset','outside'} and u['overhang']=={'left':-6.0,'right':0.0,'top':3.0,'bottom':3.0} and u['from_map'], u\""
# check-models の誤報（試用のレポート）: 本家のライブラリの縦の抵抗・ダイオード（「モデル 2.54×0」）、電解（10.1×10.1）、
# ディスク（5×8 で 90° と見えた）を、稜線の上の点で測れば印は付かない（向き 90°・裏・.wrl の差し替えも）。
# USB の口を 4 mm 前へ出した J2 だけ、はみ出し（コネクタなら意図かもと言う）
rm -rf now/cm && mkdir -p now/cm && kicad-python tests/make_checkmodels.py now/cm/cm.kicad_pcb > /dev/null 2>&1
chk_lib "kicad-plus mech check-models: 円柱・円板のモデル（縦の抵抗・ダイオード・電解・ディスク）を誤報しない、口を出した J2 だけはみ出し" "kicad-plus mech check-models now/cm/cm.kicad_pcb --json > now/cm/cm.json; test \$? -eq 1 && python3 -c \"import json; d=json.load(open('now/cm/cm.json')); p={r['ref']:r for r in d['parts']}; assert d['flagged']==['J2'] and 'outside' in p['J2']['flags'] and p['J2']['overhang']['top']>3, d['flagged']; s={k:p[k]['model_size'] for k in p}; assert abs(s['R1'][1]-2.5)<0.05 and abs(s['D1'][1]-3.62)<0.05 and max(s['C1'])<5.2 and s['C2']==[5.5,2.5] and s['C3']==[5.5,2.5] and 'wrl' in p['R2']['model'], s\" && kicad-plus mech check-models now/cm/cm.kicad_pcb | grep -q '意図どおりかも'" "footprints と 3dmodels の Resistor_THT・Diode_THT・Capacitor_THT・Connector_USB"
# 機構との受け渡し（現場のレポート 2026-12-09 の KiCad 3）: 箱の JSON（80×50・角 R3・穴 4 つ、1 つはめっき）から基板を作り、
# 書き出すと同じ座標・径に戻る。同じ JSON をもう一度読んでも穴は増えない。STEP の穴も同じ原点
mech_roundtrip() {
  local d=now/mech
  rm -rf $d && mkdir -p $d || return 1
  kicad-plus mech import mech/box.json -o $d/box.kicad_pcb > /dev/null || return 1
  kicad-plus mech import mech/box.json --board $d/box.kicad_pcb --json > $d/again.json || return 1
  kicad-plus mech export $d/box.kicad_pcb --step > /dev/null || return 1
  python3 - $d <<'PY' || return 1
import json, sys
d = sys.argv[1]
src = json.load(open("mech/box.json")); out = json.load(open(f"{d}/box.mech.json"))
assert json.load(open(f"{d}/again.json"))["holes_added"] == []
assert out["schema"] == "kicad-plus/mech-bridge/1" and out["board"]["bbox"] == [0, 0, 80, 50], out["board"]
assert sum(e["type"] == "arc" for e in out["outline"]["edges"]) == 4
got = sorted((h["x"], h["y"], h["diameter"], h["plated"]) for h in out["holes"])
want = sorted((h["x"], h["y"], h["diameter"], h.get("plated", False)) for h in src["holes"])
assert got == want, (got, want)
PY
  grep -q "CARTESIAN_POINT('',(4\.,4\.,0\.))" $d/box.step
}
chk "kicad-plus mech import → export(外形・穴の位置・径・めっきが戻る、2 回目は穴を足さない、STEP も同じ原点)" "mech_roundtrip"
chk_lib "kicad-plus mech export(コネクタ J1・J2、J2 の高さは欄の 9.5mm で z 1.6〜11.1、R1 は背が低い)" "cp now/vh.kicad_pcb now/mech/vh.kicad_pcb && kicad-plus mech export now/mech/vh.kicad_pcb > /dev/null && python3 -c \"import json; d=json.load(open('now/mech/vh.mech.json')); c={x['ref']:x for x in d['connectors']}; assert sorted(c)==['J1','J2'] and c['J2']['height']==9.5 and c['J2']['z']==[1.6, 11.1] and not d['tall_components'] and d['origin']['kind']=='bbox', d\""
chk_lib "kicad-plus mech export(DSUB の名前に MountingHole があっても足の穴は取付穴にしない。J1 は番号 0 の 2 つだけ)" "cp in.kicad_pcb now/mech/in.kicad_pcb && kicad-plus mech export now/mech/in.kicad_pcb > /dev/null && python3 -c \"import json; d=json.load(open('now/mech/in.mech.json')); j=[h for h in d['holes'] if h['ref']=='J1']; assert len(j)==2 and all(h['pad']=='0' and h['kind']=='mounting' for h in j), j\""
chk "kicad-plus netlist --json(回路図: BUS1 の 1 番は GND・名前 GND、基板: C1 の 1 番は VCC)" "kicad-plus netlist sch/interf_u.kicad_sch --json > now/net_sch.json && kicad-plus netlist in.kicad_pcb --json > now/net_pcb.json && python3 -c \"import json; s=json.load(open('now/net_sch.json')); p=json.load(open('now/net_pcb.json')); b={c['ref']:c for c in s['components']}['BUS1']; pin=[x for x in b['pins'] if x['number']=='1'][0]; assert pin['net']=='GND' and pin['name']=='GND' and pin['type'], pin; assert any(d['ref']=='BUS1' and d['pin']=='1' for n in s['nets'] if n['name']=='GND' for d in n['nodes']); c1={c['ref']:c for c in p['components']}['C1']; assert [x['net'] for x in c1['pins'] if x['number']=='1']==['VCC']; assert p['source']=='board' and len(p['nets'])>50\""
# 回路図から基板を更新（F8）: デモの回路図（pic/、基板 in.kicad_pcb と同じ pic_programmer）の C3 の値を変え、
# --dry-run の JSON に値の変更だけが出て、kicad-cli 風の別名で書いた基板が照合（自前と DRC の --schematic-parity）で一致
rm -rf now/pic && mkdir -p now/pic && cp pic/*.kicad_sch in.kicad_pcb in.kicad_pro now/pic/ && sed -i 's|(property "Value" "22uF/25V"|(property "Value" "47uF/25V"|' now/pic/in.kicad_sch
# 基板の形式の版（試用のレポート: KiCad 8 の 20240108 の基板が 10.0.6 版で 20260206 になった）。この版の pcbnew が書く形式より
# 古い基板は、書かずに終了コード 3（出力は作らない）。--allow-format-upgrade なら新しい形式で書き、JSON にそう書く。
# 同じ版の基板（8.0.9 版で KiCad 8 の基板）は形式のまま
BOARD_VER=$(kicad-python -c "import pcbnew; print(pcbnew.SEXPR_BOARD_FILE_VERSION)" 2>/dev/null | tail -1)
if [ "$BOARD_VER" -gt 20240108 ] 2>/dev/null; then
chk "pcb update-from-schematic: KiCad 8 の形式の基板は書かずに終了コード 3、--allow-format-upgrade で $BOARD_VER" "env -u KICAD_PLUS_BUILD_8 kicad-plus pcb update-from-schematic -o now/pic/v8.kicad_pcb now/pic/in.kicad_pcb > now/pic/v8.log 2>&1; test \$? -eq 3 && test ! -e now/pic/v8.kicad_pcb && grep -q 'KICAD_PLUS_BUILD_8' now/pic/v8.log && env -u KICAD_PLUS_BUILD_8 kicad-plus pcb update-from-schematic -o now/pic/v10.kicad_pcb --allow-format-upgrade --no-drc --json now/pic/in.kicad_pcb > now/pic/v10.json && grep -q '(version $BOARD_VER)' now/pic/v10.kicad_pcb && python3 -c \"import json; d=json.load(open('now/pic/v10.json')); assert d['file_format']['upgraded']=={'from':20240108,'to':$BOARD_VER,'from_kicad':8,'to_kicad':10}, d['file_format']\""
if [ -n "${KICAD_PLUS_BUILD_8:-}" ]; then
chk "pcb update-from-schematic: KICAD_PLUS_BUILD_8 があれば KiCad 8 の形式のまま書く(20240108)" "kicad-plus pcb update-from-schematic -o now/pic/v8b.kicad_pcb --json now/pic/in.kicad_pcb > now/pic/v8b.json && grep -q '(version 20240108)' now/pic/v8b.kicad_pcb && grep -q '47uF/25V' now/pic/v8b.kicad_pcb && python3 -c \"import json; d=json.load(open('now/pic/v8b.json')); assert d['file_format']=={'input':20240108,'output':20240108,'upgraded':None} and d['parity']==[], d\""
else
  skip "pcb update-from-schematic を KiCad 8 の kicad-plus で(形式のまま)" "環境変数 KICAD_PLUS_BUILD_8（8.0.9 版の build のフォルダ）が無い"
fi
else
chk "pcb update-from-schematic: KiCad 8 の基板は KiCad 8 の形式のまま(20240108)" "kicad-plus pcb update-from-schematic -o now/pic/v8.kicad_pcb --no-drc now/pic/in.kicad_pcb > /dev/null && grep -q '(version 20240108)' now/pic/v8.kicad_pcb"
fi
chk "kicad-plus pcb update-from-schematic(--dry-run は C3 の値だけ、書いた基板は照合で一致)" "kicad-plus pcb update-from-schematic --dry-run --json now/pic/in.kicad_pcb > now/pic/dry.json && kicad-cli-plus pcb update-from-schematic -o now/pic/out.kicad_pcb --allow-format-upgrade --json now/pic/in.kicad_pcb > now/pic/sync.json && python3 -c \"import json; d=json.load(open('now/pic/dry.json')); s=json.load(open('now/pic/sync.json')); assert d['values']==[{'ref':'C3','old':'22uF/25V','new':'47uF/25V'}] and not d['pad_nets'] and not d['redo_nets'] and not d['added'], d; assert s['parity']==[] and s['drc_parity']==[], s\" && grep -q '47uF/25V' now/pic/out.kicad_pcb"

chk "kicad-plus pcbsync --in-place(基板を上書き、前の版は .kicad-plus/backup/ に)" "kicad-plus pcb update-from-schematic --in-place --allow-format-upgrade --no-drc --json now/pic/in.kicad_pcb > now/pic/inplace.json; grep -q '47uF/25V' now/pic/in.kicad_pcb && ls now/pic/.kicad-plus/backup/in.001-pcbsync.kicad_pcb && ! grep -q '47uF/25V' now/pic/.kicad-plus/backup/in.001-pcbsync.kicad_pcb"

# 回路図で隠した欄（MPN・Tolerance）は基板でも隠す（試用のレポート: F.SilkS の部品の原点に見える文字で足され、silk_over_copper 120 件）。
# KiCad の F8 と同じく隠して F.Fab に置く。前の版が見える文字で足した欄（F.SilkS の原点）も 2 回目で隠す
hidden_fields() {
  local d=now/hf
  rm -rf $d && mkdir -p $d && cp pic/*.kicad_sch in.kicad_pcb in.kicad_pro $d/ || return 1
  python3 - $d/in.kicad_sch <<'PY' || return 1
import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read(); old = '\t\t(property "Value" "22uF/25V"'
add = "".join(f'\t\t(property "{k}" "{v}"\n\t\t\t(at 276.86 133.35 90)\n\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n'
              f'\t\t\t\t)\n\t\t\t\t(hide yes)\n\t\t\t)\n\t\t)\n' for k, v in (("MPN", "EEU-FR1E220"), ("Tolerance", "20%")))
assert s.count(old) == 1; open(p, "w", encoding="utf-8").write(s.replace(old, add + old))
PY
  kicad-plus pcb update-from-schematic -o $d/out.kicad_pcb --allow-format-upgrade --no-drc --json $d/in.kicad_pcb > $d/sync.json || return 1
  cat > $d/fields.py <<'PY'
import sys, pcbnew
f = pcbnew.LoadBoard(sys.argv[1]).FindFootprintByReference("C3"); want = sys.argv[2] == "hidden"
L = {pcbnew.F_SilkS: "F.SilkS", pcbnew.F_Fab: "F.Fab"}
got = {fl.GetName(): (fl.IsVisible(), L.get(fl.GetLayer())) for fl in f.GetFields() if fl.GetName() in ("MPN", "Tolerance")}
assert got == {"MPN": (not want, "F.SilkS" if not want else "F.Fab"), "Tolerance": (False, "F.Fab")}, got
print("ok")
PY
  kicad-python $d/fields.py $d/out.kicad_pcb hidden 2>/dev/null | grep -q ok || return 1
  python3 - $d/out.kicad_pcb <<'PY' || return 1
import re, sys   # 前の版の形: MPN を F.SilkS の見える文字に
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
s2 = re.sub(r'(\(property "MPN" "EEU-FR1E220"\s*\(at [^)]*\)(?:\s*\(unlocked yes\))?\s*)\(layer "F.Fab"\)\s*\(hide yes\)', r'\1(layer "F.SilkS")', s)
assert s2 != s; open(p, "w", encoding="utf-8").write(s2)
PY
  kicad-python $d/fields.py $d/out.kicad_pcb visible 2>/dev/null | grep -q ok || return 1
  kicad-plus pcb update-from-schematic --schematic $d/in.kicad_sch --in-place --no-drc --json $d/out.kicad_pcb > $d/again.json || return 1
  python3 -c "import json; d=json.load(open('$d/again.json')); assert d['hidden_fields']==[{'ref':'C3','field':'MPN'}] and not d['fields'], d" || return 1
  kicad-python $d/fields.py $d/out.kicad_pcb hidden 2>/dev/null | grep -q ok
}
chk "pcb update-from-schematic: 回路図で隠した欄は基板でも隠す(F.Fab)。前の版がシルクに出した欄も隠す" "hidden_fields"

# 部品表: 品番のリード間隔(C5 の RDE …P1 と C7 の FG18 は 2.5mm なのに 5.0mm の穴)と、部品表の値を回路図に合わせる
mkdir -p now/bom && kicad-python tests/make_bom.py in.kicad_pcb now/bom > /dev/null 2>&1
chk "kicad-plus bom check(C5・C7 だけ間隔の食い違い、終了コード 1)" "kicad-plus bom check now/bom/bom.kicad_pcb --json > now/bom/check.json 2>/dev/null; test \$? -eq 1 && python3 -c \"import json; d=json.load(open('now/bom/check.json')); assert sorted(p['ref'] for p in d['pitch'] if p['ok'] is False)==['C5','C7'] and sorted(p['ref'] for p in d['pitch'] if p['ok'])==['C4','C6'], d['pitch']\""
# 根拠の無い品番: L1 に FOO123A。未確認として出し、データシートの行を候補に。bom record で記録すると OK に
mkdir -p now/bom/datasheets && python3 tests/make_datasheet.py now/bom/datasheets/FOO.pdf && rm -f now/bom/kbom_確認済み.toml && kicad-python - now/bom/bom.kicad_pcb <<'PY' > /dev/null 2>&1
import pcbnew, sys
b = pcbnew.LoadBoard(sys.argv[1]); b.FindFootprintByReference("L1").SetField("MPN", "FOO123A"); b.Save(sys.argv[1])
PY
if command -v pdftotext >/dev/null; then
chk "kicad-plus bom check の未確認(L1 FOO123A、データシートの行が候補)と bom record" "kicad-plus bom check now/bom/bom.kicad_pcb --json 2>/dev/null > now/bom/unconf.json; python3 -c \"import json; d=json.load(open('now/bom/unconf.json')); u=[x for x in d['unconfirmed'] if x['ref']=='L1'][0]; assert any('FOO123A' in h[2] and '5.0 mm' in h[2] for h in u['hints']), u\" && kicad-plus bom record FOO123A 5.0 --src 'FOO.pdf p.1' --dir now/bom && kicad-plus bom check now/bom/bom.kicad_pcb --json 2>/dev/null > now/bom/rec.json; python3 -c \"import json; d=json.load(open('now/bom/rec.json')); assert not [x for x in d['unconfirmed'] if x['ref']=='L1'] and [p for p in d['pitch'] if p['ref']=='L1' and p['ok'] and p['rule']=='案件の記録'], d\""
else
  skip "kicad-plus bom check の未確認(L1 FOO123A、データシートの行が候補)と bom record" "データシートを読む pdftotext（poppler-utils）が無い"
fi
# 未確認に出さないもの: 品番の欄が説明文(C9)、アキシャルの抵抗(R1。間隔は曲げ方で決まる)
cp now/bom/bom.kicad_pcb now/bom/noise.kicad_pcb && kicad-python - now/bom/noise.kicad_pcb <<'PY' > /dev/null 2>&1
import pcbnew, sys
b = pcbnew.LoadBoard(sys.argv[1])
b.FindFootprintByReference("C9").SetField("MPN", "セラミックコンデンサ 0.1uF 50V")
b.FindFootprintByReference("R1").SetField("MPN", "CFS1-4CT52R103J")
b.Save(sys.argv[1])
PY
chk "kicad-plus bom check: 説明文の品番(C9)とアキシャル(R1)は未確認に出さない" "kicad-plus bom check now/bom/noise.kicad_pcb --json 2>/dev/null > now/bom/noise.json; python3 -c \"import json; d=json.load(open('now/bom/noise.json')); u=[x['ref'] for x in d['unconfirmed']]; assert 'C9' not in u and 'R1' not in u and 'C9' in d['skipped']['description'] and 'R1' in d['skipped']['axial'], d['skipped']\""
chk "部品表の見出しのふりがな(<rPh>)を読まない(品番の列が見つかる)" "python3 -c \"import sys; sys.path.insert(0, '$KICAD_LOCAL_HOME/tools'); import kbom; b=kbom.read_bom('now/bom/bom.xlsx'); assert b['cols']['pn']==2 and b['cols']['ref']==0, b['cols']\""
chk "kicad-plus bom update(R3 の 22K だけ 10K に、ほかの中身はそのまま)" "kicad-plus bom update sch/interf_u.kicad_sch now/bom/bom.xlsx -o now/bom/new.xlsx > now/bom/update.log 2>&1 && grep -q '行 4(R3): 22K → 10K' now/bom/update.log && kicad-plus bom check sch/interf_u.kicad_sch --bom now/bom/new.xlsx 2>/dev/null | grep -q '値の違い: 0 件' && python3 -c \"import zipfile; a=zipfile.ZipFile('now/bom/bom.xlsx'); b=zipfile.ZipFile('now/bom/new.xlsx'); assert [n for n in a.namelist() if a.read(n)!=b.read(n)]==['xl/worksheets/sheet1.xml']\""

# 部品の欄からの部品表（現場のレポート 2026-12-09 の KiCad 4）: interf_u の C2・C3 に型番・購入先・URL・単価（¥15）、
# R1 に $0.12、C1 は型番だけ。同じ部品は 1 行（C2, C3 で 2 個・小計 30）、足りない欄の一覧、xlsx は bom check の読み方で読める
mkdir -p now/bomx && cp sch/* now/bomx/ && kicad-plus sch now/bomx/interf_u.kicad_sch now/bomx/fields.kicad_sch bom/fields.txt --no-check > /dev/null 2>&1
chk "kicad-plus bom export(欄から xlsx と CSV、同じ部品は 1 行、通貨ごとの合計、足りない欄)" "kicad-plus bom export now/bomx/fields.kicad_sch --json > now/bomx/export.json && python3 -c \"
import json, csv, sys, zipfile
sys.path.insert(0, '$KICAD_LOCAL_HOME/tools'); import kbom
d = json.load(open('now/bomx/export.json'))
assert d['totals'] == {'JPY': 30, 'USD': 0.12}, d['totals']
assert 'C1' in d['missing']['購入先'] and 'C1' not in d['missing']['型番'] and not [r for r in d['missing']['型番'] if 'C2' in r]
rows = list(csv.reader(open('now/bomx/fields_部品表.csv', encoding='utf-8-sig')))
c2 = next(r for r in rows if r[1] == 'C2, C3'); assert c2[2] == '2' and c2[5] == 'TEST-C47P-50V' and c2[7] == 'テスト電子' and c2[12] == '30', c2
b = kbom.read_bom('now/bomx/fields_部品表.xlsx'); assert b['refs']['C3']['pn'] == 'TEST-C47P-50V' and b['refs']['C3']['count'] == 2
assert 'C4*K4' in zipfile.ZipFile('now/bomx/fields_部品表.xlsx').read('xl/worksheets/sheet1.xml').decode()
\""
chk "kicad-plus bom export --check-urls の確かめ方(開ける・HEAD を受けない店・404。ネットにはつながない)" "python3 tests/url_check_test.py $KICAD_LOCAL_HOME/tools | grep -q ok"

# 入稿データ: デモの基板は DRC の要確認があるので、確認で止まり(終了コード 3・zip なし)、
# --force で作ると外形・レジストを含む 9 ファイル、ドリルは 1 本(mm)
chk "kicad-plus fab(確認で止まる。--force で外形とレジストのある zip、ドリル 1 本)" "rm -rf now/fab && mkdir -p now/fab && cp in.kicad_pcb in.kicad_pro now/fab/; kicad-plus fab now/fab/in.kicad_pcb --json > now/fab/check.json; test \$? -eq 3 && test ! -e now/fab/in_入稿.zip && python3 -c \"import json; d=json.load(open('now/fab/check.json')); assert {c['kind'] for c in d['checks']}=={'drc'}, d\" && kicad-plus fab now/fab/in.kicad_pcb --force > now/fab/force.log; test \$? -eq 1 && test -s now/fab/in_入稿.zip && grep -q '^→ 入稿の zip: now/fab/in_入稿.zip' now/fab/force.log && python3 -c \"import zipfile; n=zipfile.ZipFile('now/fab/in_入稿.zip').namelist(); assert any(x.endswith('.gm1') for x in n) and any(x.endswith('.gts') for x in n) and [x for x in n if x.endswith('.drl')]==['in.drl'], n\" && grep -q 'unit\\|METRIC' <(unzip -p now/fab/in_入稿.zip in.drl)"
chk "kicad-plus fab --name(zip の中のファイル名とガーバーの ProjectId が英字の名前)" "kicad-plus fab now/fab/in.kicad_pcb --force --name brake -o now/fab/named.zip > /dev/null 2>&1; python3 -c \"import zipfile; z=zipfile.ZipFile('now/fab/named.zip'); n=z.namelist(); assert 'brake.drl' in n and all(x.startswith('brake') for x in n), n; g=[x for x in n if x.endswith('.gtl')][0]; assert b'%TF.ProjectId,brake,' in z.read(g)\""
chk "kicad-plus fab -o に .zip が無ければ足す(終了コード 1 = 作った・引っかかりあり、JSON の zip の場所)" "kicad-plus fab now/fab/in.kicad_pcb --force -o now/fab/order --json > now/fab/order.json; test \$? -eq 1 && test -s now/fab/order.zip && test ! -e now/fab/order && python3 -c \"import json; d=json.load(open('now/fab/order.json')); assert d['written']['zip']=='now/fab/order.zip' and d['exit_code']==1, d\""
# ドリルマーク: in.kicad_pcb の出力設定は drillshape 1。fab の zip の銅箔も、kicad-cli-plus の --board-plot-params も
# 印なし（出力設定を使わない書き出しとガーバーの中身が同じ）。fab は 基板 入稿.zip の形でも書く
gbody() { grep -v -e '^%TF.CreationDate' -e '^G04' -e '^%TF.GenerationSoftware' -e '^%TF.ProjectId' -e '^%TF.SameCoordinates' "$1"; }
fab_marks() {
  rm -rf now/fab/dm && mkdir -p now/fab/dm/plain now/fab/dm/params now/fab/dm/zip || return 1
  kicad-plus fab now/fab/in.kicad_pcb now/fab/dm/pos.zip --force > /dev/null 2>&1; test $? -eq 1 && test -s now/fab/dm/pos.zip || return 1
  python3 -c "import zipfile; zipfile.ZipFile('now/fab/dm/pos.zip').extractall('now/fab/dm/zip')" || return 1
  kicad-cli-plus pcb export gerbers --layers F.Cu -o now/fab/dm/plain/ now/fab/in.kicad_pcb > /dev/null 2>&1 || return 1
  kicad-cli-plus pcb export gerbers --board-plot-params -o now/fab/dm/params/ now/fab/in.kicad_pcb > /dev/null 2>&1 || return 1
  grep -q '(drillshape 1)' now/fab/in.kicad_pcb || return 1
  cmp -s <(gbody now/fab/dm/plain/in-top_layer.gtl) <(gbody now/fab/dm/zip/in-top_layer.gtl) || return 1
  # --board-plot-params の側は kicad-cli の修正（10.0.6 の 0109）が要る。8.0.9 には入れていないので fab の側だけ
  [ "$(kicad-cli-plus version 2>/dev/null | tail -1 | cut -d. -f1)" -ge 10 ] 2>/dev/null || return 0
  cmp -s <(gbody now/fab/dm/plain/in-top_layer.gtl) <(gbody now/fab/dm/params/in-top_layer.gtl)
}
if [ "$(kicad-cli-plus version 2>/dev/null | tail -1 | cut -d. -f1)" -ge 10 ] 2>/dev/null; then
  chk "ドリルマーク: fab の zip（基板 入稿.zip の形）と --board-plot-params のガーバーに穴の印が入らない（出力設定は drillshape 1）" "fab_marks"
else
  chk "ドリルマーク: fab の zip（基板 入稿.zip の形）に穴の印が入らない（出力設定は drillshape 1。--board-plot-params の側は 10.0.6 の 0109 が要るので、この版では確かめない）" "fab_marks"
fi
# 実装用（現場のレポート 2026-12-09 の欲しい物 5）: --assembly で部品表と実装位置、--jlcpcb で JLCPCB の BOM と CPL。
# C1 に欄 LCSC、R1 は実装しない（DNP）→ どちらの表にも R1 は無く、BOM の C1 に LCSC の品番、ガーバーの zip には入れない
kicad-python - now/fab/in.kicad_pcb <<'PY' > /dev/null 2>&1
import pcbnew, sys
b = pcbnew.LoadBoard(sys.argv[1]); b.FindFootprintByReference("C1").SetField("LCSC", "C00000"); b.FindFootprintByReference("R1").SetDNP(True); b.Save(sys.argv[1])
PY
chk "kicad-plus fab --assembly --jlcpcb(部品表・実装位置・JLCPCB の BOM と CPL を zip の隣に。DNP の R1 は無い)" "kicad-plus fab now/fab/in.kicad_pcb --force --assembly --jlcpcb --json > now/fab/asm.json; test \$? -eq 1 && python3 -c \"
import json, csv, zipfile
d = json.load(open('now/fab/asm.json')); names = sorted(f.rsplit('/', 1)[-1] for f in d['assembly']['files'])
assert names == ['in_BOM_JLCPCB.csv', 'in_CPL_JLCPCB.csv', 'in_実装位置.csv', 'in_部品表.csv', 'in_部品表.xlsx'], names
cpl = list(csv.reader(open('now/fab/in_CPL_JLCPCB.csv'))); bom = list(csv.reader(open('now/fab/in_BOM_JLCPCB.csv')))
assert cpl[0] == ['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'] and bom[0] == ['Comment', 'Designator', 'Footprint', 'LCSC Part #']
assert not [r for r in cpl if r[0] == 'R1'] and not [r for r in bom if 'R1' in r[1].split(',')]
assert [r for r in bom if r[1] == 'C1'][0][3] == 'C00000' and all(r[1].endswith('mm') and 0 <= float(r[4]) < 360 for r in cpl[1:])
assert not [n for n in zipfile.ZipFile(d['written']['zip']).namelist() if n.endswith('.csv') or n.endswith('.xlsx')]
\""
chk "kicad-cli の引数の誤りを最後にもう一度(標準エラー、終了コード 1)" "kicad-cli-plus pcb export drill --no-such-option -o now/ in.kicad_pcb 2>&1 >/dev/null | tail -1 | grep -q '^Error: Unknown argument: --no-such-option'"

# ksim の例題(tools/ksim/examples/rc)が回り、1ms の出力が理論値(3.16V)の近くで判定 OK。TOML の誤りは Traceback でなく 1 行と終了コード 2
# 例題の回路図は KiCad 10 の形式。KiCad 8 の版では開けないので飛ばす
if [ "$(kicad-cli-plus version 2>/dev/null | tail -1 | cut -d. -f1)" -ge 10 ] 2>/dev/null; then
  chk "kicad-plus sim: 例題 examples/rc が回る(1ms の出力 3.16V、判定 OK)" "rm -rf now/ksim_rc; (cd $KICAD_LOCAL_HOME/tools/ksim/examples/rc && kicad-plus sim run 手順.toml --out $PWD/now/ksim_rc --runs 5) > now/ksim_rc.log 2>&1 && grep -q '1ms の出力: 3.16 V' now/ksim_rc.log && grep -q '| 1ms の出力 | 3.16 V .* OK' now/ksim_rc/結果.md"
  # 手順の書き方（試用のレポート）: dc の電源の名前の大文字小文字、dc での i(電源)、[extra] の素子の i()、名前の重なり、
  # ngspice の誤りをそのまま、[ratings] で定格を足す・上書き
  chk "kicad-plus sim: dc の名前は大文字小文字を問わない・i(電源)・i([extra] の素子)・名前の重なり・ngspice の誤り・[ratings]" "bash tests/ksim_runfile_test.sh $KICAD_LOCAL_HOME/tools/ksim $PWD/now/ksim_rf | grep -qx ok"
else
  echo "  --  kicad-plus sim: 例題 examples/rc(回路図が KiCad 10 の形式なので KiCad 8 の版では飛ばす)"
fi
printf 'title = "x"\n[analysis\ntran = "1u 1m"\n' > now/bad.toml
chk "kicad-plus sim: 手順の TOML の誤りは ファイル:行 の 1 行(Traceback なし)で終了コード 2" "kicad-plus sim run now/bad.toml > now/bad_toml.log 2>&1; test \$? -eq 2 && grep -q '^now/bad.toml:2:' now/bad_toml.log && ! grep -q Traceback now/bad_toml.log"
chk "道具の引数の誤りは日本語(使い方の名前は kicad-plus の命令)、終了コード 2" "kicad-plus drc --no-such-option in.kicad_pcb > now/args.log 2>&1; test \$? -eq 2 && grep -q '^kicad-plus drc: 引数の誤り: 知らない引数: --no-such-option' now/args.log"
chk "kicad-plus --version(kicad-plus の版と土台の KiCad の版)" "kicad-plus --version > now/version.log && grep -q '^kicad-plus .' now/version.log && grep -q '土台の版' now/version.log"
chk "kicad-gerber は起動のたびに schema の Error を出さない" "kicad-gerber info now/g/in-top_layer.gtl > now/gerber_info.log 2>&1 && ! grep -q 'schema file' now/gerber_info.log"
# ksim のモデルの出どころ: 値の対応で別の品物(P6KE39A を 6.8V 品)・値が記号の名前・状態を決めていないスイッチは未確認
chk "ksim: モデルの出どころと未確認(黙って代用しない)" "python3 tests/ksim_provenance_test.py $KICAD_LOCAL_HOME/tools/ksim | grep -q ok"

# ここから下の試験の材料（ingest/・zener/）は KiCad 10 の形式で保存してある。KiCad 8 の版では開けないので飛ばす
kmajor=$(kicad-cli-plus version 2>/dev/null | tail -1 | cut -d. -f1)
if [ "${kmajor:-0}" -ge 10 ] 2>/dev/null; then
# 別の道具の基板の取り込み（Zener 風: 部品番号 J1 に欄 Path=J_USB、未使用の端子のネットが NC_J_USB_…、ネット名に / が無い、
# PWR_FLAG が無い）。取り込んだ直後に power_pin_not_driven 0・net_conflict 0、VBUS の配線は残り、J_USB は縁の約束を守れていない
chk_lib "kicad-plus ingest(PWR_FLAG・ネット名・未接続の印。power_pin_not_driven 0・net_conflict 0、配線は残る)" "rm -rf now/ingest; kicad-plus ingest ingest/probe.kicad_sch ingest/probe.kicad_pcb --out now/ingest/probe.kicad_pcb --intent ingest/intent.json --json > now/ingest.json; python3 -c \"import json; d=json.load(open('now/ingest.json')); c=d['counts']; assert c['power_pin_not_driven']==0 and c['net_conflict']==0, c; assert len(d['pwr_flag']['added'])==2 and len(d['no_connect']['added'])==7, (d['pwr_flag'], d['no_connect']); assert {'old':'VBUS','new':'/VBUS'} in d['sync']['renamed_nets'] and d['sync']['tracks_removed']==0; assert not [v for v in d['erc']['violations'] if v['type'] in ('pin_not_connected','power_pin_not_driven')]; p=[x for x in d['placement'] if x['rule']['ref']=='J_USB'][0]; assert p['ref']=='J1' and not p['ok'], p\" && grep -q '(segment' now/ingest/probe.kicad_pcb" "symbols の power:PWR_FLAG と footprints"
chk "kicad-plus ingest --place(J_USB を向きそのまま縁へ。ルーターで動かせない部品は線が無ければそのまま)" "kicad-plus ingest ingest/probe.kicad_sch ingest/probe.kicad_pcb --out now/ingest/placed.kicad_pcb --intent ingest/intent.json --place --json > now/ingest_place.json; python3 -c \"import json; d=json.load(open('now/ingest_place.json')); assert [x for x in d['placed'] if x['ref']=='J1' and x['ok']], d['placed']; p=[x for x in d['placement'] if x['rule']['ref']=='J_USB'][0]; assert p['ok'] and p['edge_gap_mm']<=1.5, p\""
chk "kicad-plus lint: 標準のライブラリに無い記号(Zener 風)でも種類を推して点検(出力のコンデンサ抜け)" "kicad-plus lint ingest/zen_lint.kicad_sch | grep -q 'VOUT 端子(/V3V3)に GND へのコンデンサが無い'"
chk "kicad-plus erc: 項目にネット名(電源記号は値、ラベルは名前)" "kicad-plus erc ingest/probe.kicad_sch --json > now/erc_nets.json; python3 -c \"import json; d=json.load(open('now/erc_nets.json')); n=sum([v['nets'] for v in d['violations'] if v['type']=='power_pin_not_driven'],[]); assert '/VBUS' in n and '/GND' in n, d['violations']\""
chk "kicad-plus drc: 部品のライブラリ由来(USB4105 の穴と GND のパッド)を分ける" "kicad-plus drc ingest/usbc.kicad_pcb --json > now/drc_lib.json; python3 -c \"import json; d=json.load(open('now/drc_lib.json')); assert not [v for v in d['violations'] if v['type']=='hole_clearance'] and len([v for v in d['from_footprint_library'] if v['type']=='hole_clearance' and v['footprint']=='J_USB'])==4, d['from_footprint_library']\""
chk "kicad-plus drc: 日本語の環境でも(配布版は KiCad の説明が日本語になる)ライブラリ由来を分ける" "LANG=ja_JP.UTF-8 LC_ALL=ja_JP.UTF-8 kicad-plus drc ingest/usbc.kicad_pcb --json > now/drc_lib_ja.json; python3 -c \"import json; d=json.load(open('now/drc_lib_ja.json')); assert not [v for v in d['violations'] if v['type']=='hole_clearance'] and len([v for v in d['from_footprint_library'] if v['type']=='hole_clearance' and v['footprint']=='J_USB'])==4, d['from_footprint_library']\""

# 本物の Zener（pcbc 0.4.100）の書き出しそのまま（zener/: probe_power.zen から pcb apply。外形が無いので --outline で作る）。
# 記号はライブラリ名なし（R_Small）、欄 Path は C_IN.C 形、フットプリントは自前の表、3D モデルは埋め込み
chk_lib "Zener: ingest で power_pin_not_driven 0・net_conflict 0、誤報なし(フットプリント・埋め込みの 3D)、C_IN.C を C_IN と照合" "rm -rf now/zener; python3 $KICAD_LOCAL_HOME/adapters/zener.py zener/probe_power.zen --pcb zener/probe_power.kicad_pcb --sch zener/probe_power.kicad_sch --intent zener/intent.json --out now/zener/probe_power.kicad_pcb --outline 2 --json > now/zener.json; python3 -c \"import json; d=json.load(open('now/zener.json')); c=d['counts']; assert c['power_pin_not_driven']==0 and c['net_conflict']==0, c; k={x['kind'] for x in d['checks']}; assert not k & {'unresolved_footprint','missing_3d_model','erc','parity'}, d['checks']; p={x['rule']['ref']: x for x in d['placement']}; assert p['C_IN']['ref']=='C1' and p['J_USB']['ref']=='J2' and p['J_USB']['facing']=='bottom', p; assert d['outline']['made'], d['outline']\"" "symbols の power:PWR_FLAG と footprints"
chk_lib "Zener: --place で USB-C の口(PCB Edge の印)を縁にぴったり・C_IN を U_LDO の近くへ(要確認なし)。left なら 270° 回す" "python3 $KICAD_LOCAL_HOME/adapters/zener.py zener/probe_power.zen --pcb zener/probe_power.kicad_pcb --sch zener/probe_power.kicad_sch --intent zener/intent.json --out now/zener/any.kicad_pcb --outline 2 --place --json > now/zener_any.json; sed 's/\"edge\": \"any\"/\"edge\": \"left\"/' zener/intent.json > now/zener_left.json; python3 $KICAD_LOCAL_HOME/adapters/zener.py zener/probe_power.zen --pcb zener/probe_power.kicad_pcb --sch zener/probe_power.kicad_sch --intent now/zener_left.json --out now/zener/left.kicad_pcb --outline 2 --place --json > now/zener_left_r.json; python3 -c \"import json; a=json.load(open('now/zener_any.json')); b=json.load(open('now/zener_left_r.json')); pa=[x for x in a['placement'] if x['rule']['ref']=='J_USB'][0]; pb=[x for x in b['placement'] if x['rule']['ref']=='J_USB'][0]; assert pa['ok'] and pa['facing']=='bottom' and abs(pa['edge_gap_mm'])<0.01, pa; assert a['ok'], a['checks']; assert [x for x in a['placement'] if x['rule']['ref']=='C_IN' and x['ok']], a['placement']; assert pb['ok'] and pb['facing']=='left' and [x for x in b['placed'] if x['rotated']==270], (pb, b['placed'])\"" "footprints"
chk "Zener: lint は NC_ のネットをつなぎ忘れと言わない、記号の種類を推す" "kicad-plus lint zener/probe_power.kicad_sch > now/zener_lint.txt; ! grep -q 'NC_J_USB' now/zener_lint.txt && grep -q 'TLV75801PDRV → LDO' now/zener_lint.txt"
chk "kicad-plus models: 埋め込みの 3D モデル(kicad-embed://)を見つかった扱い" "kicad-plus models zener/probe_power.kicad_pcb | grep -q 'すべて見つかった'"
# 端子名に「/」がある部品（D1/TX など、Arduino Nano ESP32 の形）を未接続のまま置いた回路図（tests/make_slashpins.py で作る）。
# pcbsync が作るネットは KiCad の書き方（{slash}）で、DRC の照合に net_conflict が出ない。取付穴 H1〜H4 の「部品表から除く」も
# 回路図に合わせる（footprint_symbol_mismatch が出ない）
rm -rf now/slash && python3 tests/make_slashpins.py now/slash > /dev/null
printf '(kicad_pcb (version %s) (generator "pcbnew") (generator_version "9.0") (general (thickness 1.6)) (paper "A4") (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user)) (setup (pad_to_mask_clearance 0)) (net 0 ""))\n' "${BOARD_VER:-20240108}" > now/slash/empty.kicad_pcb   # この版の形式（古い形式だと pcbsync が止まる）
chk_lib "pcbsync: 端子名の「/」は {slash} でネットを作る（DRC の照合 0 件・終了コード 0。取付穴の部品表の属性も回路図に）" "kicad-plus pcbsync now/slash/slash.kicad_sch now/slash/empty.kicad_pcb now/slash/slash.kicad_pcb --json > now/slash/sync.json; test \$? -eq 0 && grep -qF 'unconnected-(A1-D1{slash}TX-Pad1)' now/slash/slash.kicad_pcb && python3 -c \"import json; d=json.load(open('now/slash/sync.json')); assert d['drc_parity'] == [] and d['parity'] == [], d['drc_parity']\"" "footprints の PinHeader と MountingHole"
# 前の pcbsync が書いた形（名前の中が「/」のまま）: drc は書き方だけの違いを参考に分け、pcbsync で名前をそろえる（配線は消さない）
slash_old() { sed 's/{slash}/\//g' now/slash/slash.kicad_pcb > now/slash/old.kicad_pcb && cp now/slash/slash.kicad_sch now/slash/old.kicad_sch && cp now/slash/slash.kicad_pro now/slash/old.kicad_pro; }
chk_lib "kicad-plus drc: ネット名の書き方だけの違い（「/」と {slash}）は net_name_spelling で参考（net_conflict にしない）" "slash_old && kicad-plus drc now/slash/old.kicad_pcb --json > now/slash/old_drc.json; python3 -c \"import json; d=json.load(open('now/slash/old_drc.json')); t=[v['type'] for v in d['schematic_parity']]; assert t.count('net_name_spelling') == 3 and 'net_conflict' not in t, t\"" "footprints の PinHeader と MountingHole"
chk_lib "pcbsync: 前の書き方の基板のネット名をそろえる（つながりは同じ、配線を消さない、照合 0 件）" "kicad-plus pcb update-from-schematic --in-place --json now/slash/old.kicad_pcb > now/slash/old_sync.json; test \$? -eq 0 && python3 -c \"import json; d=json.load(open('now/slash/old_sync.json')); assert len(d['renamed_nets']) == 3 and d['tracks_removed'] == 0 and d['drc_parity'] == [], d\"" "footprints の PinHeader と MountingHole"
# sch noconnect（端子は番号か名前、2 回目は何も変えない）と sch set の属性（取付穴を部品表から除く → pcbsync で
# footprint_symbol_mismatch が消える。フットプリントの「部品表から除く」は残る）
mkdir -p now/slash2 && python3 tests/make_slashpins.py now/slash2 > /dev/null && cp now/slash/empty.kicad_pcb now/slash2/
chk "kicad-plus sch noconnect（番号と名前 D0/RX で 3 本、接続点に印。2 回目は書かない。ラベルでつながる GND は付けない。2 本ある名前は誤り）" "kicad-plus sch noconnect now/slash2/slash.kicad_sch A1.GND > now/slash2/nc0.log 2>&1; test \$? -eq 1 && grep -q '番号 3, 5' now/slash2/nc0.log && kicad-plus sch noconnect now/slash2/slash.kicad_sch A1.1,A1.D0/RX,A1.VUSB/5V,A1.3 --json > now/slash2/nc.json && python3 -c \"import json; d=json.load(open('now/slash2/nc.json')); assert len(d['noconnect']['added']) == 3 and d['noconnect']['connected'] == ['A1.3(GND)'], d\" && grep -qF '(at 96.52 97.79)' now/slash2/slash.kicad_sch && cp now/slash2/slash.kicad_sch now/slash2/once.kicad_sch && kicad-plus sch noconnect now/slash2/slash.kicad_sch A1.1,A1.D0/RX,A1.VUSB/5V --json > now/slash2/nc2.json && cmp -s now/slash2/slash.kicad_sch now/slash2/once.kicad_sch && python3 -c \"import json; d=json.load(open('now/slash2/nc2.json')); assert not d['changed'] and len(d['noconnect']['already']) == 3\" && kicad-plus erc now/slash2/slash.kicad_sch --json > now/slash2/erc.json; python3 -c \"import json; d=json.load(open('now/slash2/erc.json')); assert not [v for v in d.get('violations', []) if v['type'] == 'pin_not_connected'], d\""
chk "kicad-plus sch noconnect: 同じ端子を番号と名前で（A1.2 と A1.D0/RX）指定しても 1 回に数える（「印がもうある」を 2 回出さない）" "kicad-plus sch noconnect now/slash2/slash.kicad_sch A1.2,A1.D0/RX > now/slash2/nc_dup.log 2>&1; test \$(grep '印がもうある' now/slash2/nc_dup.log | grep -o 'A1.2(D0/RX)' | wc -l) -eq 1 && grep -q '同じ端子を 2 回以上' now/slash2/nc_dup.log && kicad-plus sch noconnect now/slash2/slash.kicad_sch A1.2,A1.D0/RX --json 2>/dev/null > now/slash2/nc_dup.json; python3 -c \"import json; d=json.load(open('now/slash2/nc_dup.json'))['noconnect']; assert d['already']==['A1.2(D0/RX)'] and d['duplicate']==['A1.2(D0/RX)'], d\""
chk "kicad-plus sch set --exclude-from-bom（in_bom だけ変わる。--include-in-bom で戻る）" "cp now/slash2/slash.kicad_sch now/slash2/attr.kicad_sch && kicad-plus sch set now/slash2/attr.kicad_sch H1-H4 --exclude-from-bom --no-check > /dev/null && test \$(grep -c '(in_bom no)' now/slash2/attr.kicad_sch) -eq 4 && test \$(diff now/slash2/slash.kicad_sch now/slash2/attr.kicad_sch | grep -c '^>') -eq 4 && kicad-plus sch set now/slash2/attr.kicad_sch H1-H4 --include-in-bom --no-check > /dev/null && cmp -s now/slash2/slash.kicad_sch now/slash2/attr.kicad_sch"
chk_lib "取付穴: sch set --exclude-from-bom → pcbsync で footprint_symbol_mismatch 0（基板の取付穴は部品表から除いたまま）" "kicad-plus sch set now/slash2/slash.kicad_sch H1,H2,H3,H4 --exclude-from-bom --no-check > /dev/null && kicad-plus pcbsync now/slash2/slash.kicad_sch now/slash2/empty.kicad_pcb now/slash2/slash.kicad_pcb --json > now/slash2/sync.json; test \$? -eq 0 && python3 -c \"import json; d=json.load(open('now/slash2/sync.json')); assert d['drc_parity'] == [] and not d.get('attributes'), d\" && test \$(grep -c 'exclude_from_bom' now/slash2/slash.kicad_pcb) -eq 4" "footprints の PinHeader と MountingHole"
# 未配置の部品（pcbsync が基板の外に仮置きしたまま）: route は終わりに一覧を出して終了コード 1、その部品への配線は NG、
# place <部品> auto で findspace のいちばん良い所へ（向きはそのまま）、全部置けば 0。autoroute（Freerouting）は始めない
python3 -c "
s=open('now/slash2/slash.kicad_pcb').read().rstrip()
open('now/slash2/staged.kicad_pcb','w').write(s[:-1]+'\t(gr_rect (start 40 40) (end 70 65) (stroke (width 0.1) (type default)) (fill no) (layer \"Edge.Cuts\") (uuid \"3b0e6f4e-0000-4000-8000-000000000001\"))\n)\n')" 2>/dev/null && cp now/slash2/slash.kicad_pro now/slash2/staged.kicad_pro
chk_lib "kicad-route: 未配置の部品の一覧と終了コード 1、未配置の部品への autoroute は NG" "printf 'autoroute A1.1 A1.2\n' | kicad-route now/slash2/staged.kicad_pcb - - > now/slash2/staged.log 2>&1; test \$? -eq 1 && grep -q '未配置の部品が 5 個' now/slash2/staged.log && grep -q 'NG A1 はまだ基板の外' now/slash2/staged.log" "footprints の PinHeader と MountingHole"
chk_lib "kicad-route: place <部品> auto で全部置くと終了コード 0（向きはそのまま、未配置の一覧なし）" "printf 'place A1 auto\nplace H1 auto\nplace H2 auto\nplace H3 auto\nplace H4 auto\n' | kicad-route now/slash2/staged.kicad_pcb now/slash2/placed.kicad_pcb - > now/slash2/placed.log 2>&1; test \$? -eq 0 && grep -q '成功 5 / 失敗 0' now/slash2/placed.log && ! grep -q '未配置' now/slash2/placed.log && grep -q 'A1 を候補 1 番目の .* 0° へ置いた' now/slash2/placed.log" "footprints の PinHeader と MountingHole"
chk_lib "kicad-route: 置き場所の無い findspace・place auto は NG（終了コード 1、部品は元の場所のまま）" "printf 'findspace H1 0.5 40,40,41,41\nplace H1 auto 0.5 40,40,41,41\n' | kicad-route now/slash2/placed.kicad_pcb - - > now/slash2/nospace.log 2>&1; test \$? -eq 1 && grep -q '成功 0 / 失敗 2' now/slash2/nospace.log && grep -q 'H1 を置ける空きが無い' now/slash2/nospace.log" "footprints の PinHeader と MountingHole"
chk_lib "kicad-plus autoroute: 未配置の部品があれば Freerouting を始めず一覧（終了コード 1）" "kicad-plus autoroute now/slash2/staged.kicad_pcb now/slash2/ar.kicad_pcb > now/slash2/ar.log 2>&1; test \$? -eq 1 && grep -q '未配置の部品が 5 個' now/slash2/ar.log && test ! -e now/slash2/ar.kicad_pcb" "footprints の PinHeader と MountingHole"
else
  echo "  --  ingest・Zener・erc のネット名・drc のライブラリ由来: 材料が KiCad 10 の形式なので飛ばした（この版は ${kmajor:-?}）"
fi

# --net の名前は先頭の「/」（回路図の一番上の階層）があってもなくても当たり、どれを使ったかを言う
mkdir -p now/netname && cp in.kicad_pcb in.kicad_pro now/netname/
chk "finish zone --net /VCC（基板は VCC）・finish widen --net PC-CLOCK-OUT（基板は /PC-CLOCK-OUT）を読み替えて、そう言う" "kicad-plus finish zone now/netname/in.kicad_pcb now/netname/z.kicad_pcb --net /VCC --json > now/netname/z.json 2>/dev/null && python3 -c \"import json; d=json.load(open('now/netname/z.json')); assert d['ok'] and d['net'] == 'VCC' and '/' in d['net_note'], d\" && kicad-plus finish widen now/netname/in.kicad_pcb now/netname/w.kicad_pcb --net PC-CLOCK-OUT --current 1 --json > now/netname/w.json 2>/dev/null && python3 -c \"import json; d=json.load(open('now/netname/w.json')); assert d['ok'] and d['net'] == '/PC-CLOCK-OUT', d\" && kicad-plus finish zone now/netname/in.kicad_pcb now/netname/x.kicad_pcb --net NOPE > now/netname/x.log 2>&1; test \$? -eq 1 && grep -q 'ネットが無い: NOPE' now/netname/x.log"
if [ "${kmajor:-0}" -ge 10 ] 2>/dev/null; then
  chk "kicad-route unroute PC-CLOCK-OUT（基板は /PC-CLOCK-OUT）を読み替えて消す" "printf 'unroute PC-CLOCK-OUT\n' | kicad-route now/netname/in.kicad_pcb - - > now/netname/route.log 2>&1; grep -q 'OK unroute PC-CLOCK-OUT' now/netname/route.log && grep -q '/PC-CLOCK-OUT を使った' now/netname/route.log"
else
  echo "  --  kicad-route unroute の名前の読み替え（先頭の /）: kicad_route の修正（10.0.6 の 0108）が要るので飛ばした（この版は ${kmajor:-?}。名前は基板のとおり /PC-CLOCK-OUT と書く）"
fi
chk "kicad-plus view --net PC-CLOCK*（先頭の / なし）でも強調する" "kicad-plus view now/netname/in.kicad_pcb -o now/netname/v.png --net 'PC-CLOCK*' --json > now/netname/v.json 2>/dev/null && python3 -c \"import json; d=json.load(open('now/netname/v.json')); assert d['nets'] == ['/PC-CLOCK*'] and d['net_notes'], d\""

# 読むだけのコマンド（回路図の PDF 書き出し・netlist）はプロジェクトの .kicad_prl / .kicad_pro を書き換えない
# （kicad-cli は閉じるときに書いていた。git の差分に出た: 2026-12-10 の報告）
if [ "${kmajor:-0}" -ge 10 ] 2>/dev/null; then
  mkdir -p now/prl && cp sch/interf_u.kicad_sch sch/interf_u.kicad_pro now/prl/ && printf '{\n  "meta": {\n    "filename": "interf_u.kicad_prl",\n    "version": 3\n  }\n}\n' > now/prl/interf_u.kicad_prl
  chk "sch export pdf・netlist で .kicad_prl・.kicad_pro が変わらない" "(cd now/prl && md5sum interf_u.kicad_prl interf_u.kicad_pro > ../prl.md5) && kicad-plus cli sch export pdf -o now/prl/o.pdf now/prl/interf_u.kicad_sch >/dev/null 2>&1 && kicad-plus netlist now/prl/interf_u.kicad_sch --json >/dev/null 2>&1 && test -s now/prl/o.pdf && (cd now/prl && md5sum -c --quiet ../prl.md5)"
else
  echo "  --  読むだけのコマンドで .kicad_prl が変わらない: 材料の回路図が KiCad 10 の形式なので飛ばした（この版は ${kmajor:-?}）"; skips=$((skips+1))
fi

# 失敗を失敗と言うか・元の物を壊さないか（tests/failures_test.sh。1 件ずつ）
fchk() { chk "$2" "bash tests/failures_test.sh $1"; }
fchk route_schema "kicad-route は起動のたびに schema の Error を出さない"
fchk silkfix_help "kicad-plus silkfix --help は使い方（値の無い --r・知らない引数は終了コード 2）"
fchk broken_board "壊れた・空・別の中身の基板は、どの命令も理由と終了コード 2（Traceback や落ちて止まるのでなく）"
fchk unwritable "書けない場所には「書いた」と言わず終了コード 4（控えを作れない上書きはしない。無いフォルダは作る）"
fchk clean_typo "kicad-plus clean: 無い名前（打ち間違い）では何も消さず終了コード 2"
fchk undo_keeps "undo を続けても、戻す前の版（undone/）を上書きしない。控えの番号が 999 を超えても見つける"
fchk route_no_value "kicad-route ... --instructions（値なし）は使い方の誤りで終わる（止まらずメモリを食い続けない）"
fchk diff_fails "fabdiff・renderdiff: 読めない基板・無い基板・無い視点・書けない場所は「差なし」と言わず終了コード 2・4"
fchk review_honest "kicad-plus review: DRC・3D・製造データを出せなければ「要確認」と終了コード 1。シルクの違いも数える"
fchk dotted_names "名前に点のある設計（基板 v1.2）を、点の前まで同じ別の設計（基板 v1）と取り違えない（review・mech import）"
fchk step_o "kicad-plus step は -o 出力.step も受ける（ほかの命令と同じ）"
fchk patches_list "kicad-plus patches が変更の一覧を出す"
fchk view_args "kicad-plus view: --region・--layers の誤り、書けない出力を理由と終了コードで（前は Traceback と、何も描かない画像）"
fchk view_arc "kicad-plus view: 円弧の配線を円弧で描く（両端を結ぶ直線でなく）"
fchk net_brackets "ネット名の [ ]（DATA[0]）を --net・ネットクラスの割り当てで文字として比べる"
fchk netclass_priority "ネットクラスが重なるネットは、KiCad と同じく優先順位の高いクラスの幅と比べる（drc --strict）"
fchk models_order "kicad-plus models --assign: 引数の順を問わず元の基板を変えない（-o に値が無ければ使い方の誤り）"
fchk rebuild_rc "kicad-plus rebuild: ビルドに失敗したら終了コードも失敗"
fchk sch_units "kicad-plus sch: set・rename・delete が複数単位の部品の全部の単位に、Reference は instances にも効く。上書きは控える"
fchk sch_reads "kicad-plus sch: 引用符の中の #、壊れた回路図、無い手順ファイル、ある番号の追加を正しく扱う"
fchk no_leftovers "道具が一時フォルダを残さない（drc・erc・stats・why・lint・sch・review）"
fchk sim_values "ksim: 値の読み方（1meg・0.1u50V・読めない値）と、R_Small・R_US・C_Small など描き方の違う記号"
fchk sim_nan "ksim: ばらつき・総当たりで測れない回（cross が届かない）があれば OK と言わない"
fchk bom_values "kicad-plus bom: 10M と 10m を別の値とみる、セルの中の改行、読めない部品表の理由と終了コード 2"
fchk sync_inputs "pcbsync: ライブラリの指定が無い・見つからないフットプリントは一覧に出して続ける。--at・mech import の JSON の誤りは理由で"
fchk finish_numbers "kicad-plus finish: 0・負・大きすぎる値は理由で止まる（--pitch 0 が終わらない、--round が外形より大きい）"
fchk finish_room "finish: ビアが縁に乗らない・同じベタを重ねない・太くした配線がほかの銅に当たらない"
fchk outside_board "kicad-plus new で作った基板。外形の外の部品と、二重の外形を drc・fab が止める"
if [ -d /usr/share/kicad/symbols ]; then
  fchk sch_typos "kicad-plus sch: 無い端子・欄の打ち間違い・順の取り違えを言う。出力を省くと上書き、insert は短い線を延ばす"
  fchk sync_empty_fp "pcbsync・sch: フットプリントの欄が空の部品を黙って飛ばさない"
  fchk sch_names "kicad-plus sch: 欄の名前の打ち間違いを断る。info でライブラリの記号の端子が見られる"
fi
[ "${kmajor:-10}" -ge 10 ] 2>/dev/null && fchk route_values "kicad-route: 数でない値・知らない層や指定・違うネットを、落ちたり黙って通したりせず言う"
[ "${kmajor:-10}" -ge 10 ] 2>/dev/null && fchk route_reasons "kicad-route: 届かない理由を言う。1 つもできなければ書かない。書けなければ終了コード 4"
fchk sch_info_json "kicad-plus sch info --json は JSON を出す"
fchk dirdiff_missing "kicad-gerber dirdiff: 無い・空のフォルダ、壊れた zip は「差なし」と言わず終了コード 2"
fchk bad_args "無い jar・書けない --md/--dir・入力なしの sim parts を、Traceback や黙った代役でなく理由と終了コードで断る"
fchk bom_prices "kicad-plus bom: 1 個の値段と決められない書き方（100円/10個・1K）を合計に入れず、読めないと言う"
fchk bom_own_export "kicad-plus bom check: 自分で書き出した部品表と食い違わない（実装しない部品・合計の行）"
fchk finish_checks "finish: 輪の無いビア・無い層・桁違いの銅の厚さを、作る前に断る"
fchk file_errors "読めない・書けないファイルを、英語の errno でなく日本語の理由と終了コード 2・4 で"
fchk view_region_out "kicad-plus view: 基板から外れた --region で真っ白な画像を作らない"
fchk fab_narrow "kicad-plus fab: ネットクラスより細い配線を、止めずに参考として知らせる"
fchk broken_board_fab "fab・ingest: 途中で切れた・空の基板を、日本語の一言と終了コード 2 で"
fchk fab_empty "kicad-plus fab: 部品も配線も無い基板で入稿の zip を作らない"
if [ "${kmajor:-0}" -ge 10 ] 2>/dev/null; then
  fchk sync_delete "pcbsync --delete: 残る部品の配線を消さず、要らない切れ端だけ消して数を言う"
  fchk bom_dnp "sch・review: 実装しない・部品表から除くの変更も部品表の差に出る"
  fchk zone_connect "kicad-plus finish zone --connect・--pads: 橋の足りないパッドを直結に"
  fchk silk_body "kicad-plus silkfix: 部品番号を部品の胴体の下に置かない"
  fchk sch_tidy "kicad-plus sch tidy: どの端子にもつながらないラベル・線だけを消す"
  fchk sch_hierarchy "kicad-plus sch --root: 階層の中のシートを、設計全体の部品番号とネットを見て直す"
  fchk sch_place "kicad-plus sch add: ほかの線に触れてつながる所は知らせ、空いている所を言う。R? は空き番号"
  fchk sch_move "kicad-plus sch move: 部品を動かしても接続は変わらない。重なる所は知らせ、空いている所を言う"
  fchk review_library "kicad-plus review: 部品のライブラリ由来の違反は drc・fab と同じく要確認にしない"
  fchk json_error "--json: 失敗しても標準出力が JSON（ok・exit_code・error）"
else
  echo "  --  小さな USB の基板（test/usbled）の 7 件: 材料が KiCad 10 の形式なので飛ばした（この版は ${kmajor:-?}）"; skips=$((skips+1))
fi
[ "${kmajor:-10}" -ge 10 ] 2>/dev/null && fchk route_near "kicad-route: 同じ番号の端子は近い方へ、番号の文字は部品のそばに"

# まっすぐ向き合った 2 枚のベタの、狭すぎるすき間（10.0.6 の 0119）
if [ "${kmajor:-0}" -ge 10 ] 2>/dev/null; then
  chk "drc: 向き合った 2 枚のベタの狭すぎるすき間を、並びによらず報告する" "kicad-python zone_gap.py now"
fi

# プロジェクトのロック(~<名前>.kicad_pro.lck)を残さない(kicad_route は前は終わるときに外さなかった)
chk "プロジェクトのロック(~*.kicad_pro.lck)が残っていない" "test -z \"\$(find . -name '~*.lck' -newer now/in.rpt)\""

# 終了コード: 配線の比較か道具の確認に NG が 1 つでもあれば 1（自動の試験が失敗を見逃さないように）
skipped_note=""
[ "$skips" -ne 0 ] && skipped_note="（飛ばした試験 $skips 件: 上の -- の行）"
if [ "$route_rc" -ne 0 ] || [ "$fails" -ne 0 ]; then
  echo "NG あり（配線の比較: $([ "$route_rc" -eq 0 ] && echo OK || echo NG)、道具の確認の NG: $fails 件）$skipped_note"
  exit 1
fi
echo "すべて OK$skipped_note"
