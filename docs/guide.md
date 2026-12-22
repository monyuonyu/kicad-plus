# kicad-plus の手引き

KiCad をソースからビルドし（いまの土台は 10.0.6。KiCad 8 の形式のまま使う人のために 8.0.9 版もある）、
画面なしで基板を扱う道具と、新しい開発版・MR からの機能を取り込んだもの。**保存形式は土台の版のまま**
（8.0.9 版は KiCad 8 の形式で書き、KiCad 8 で開ける。10.0.6 版は KiCad 10 の形式で書くので、KiCad 8 の基板を
10.0.6 版で書き直すと KiCad 8 では開けなくなる。`pcb update-from-schematic` は書く前に止まり、
`KICAD_PLUS_BUILD_8=<8.0.9 版の build>` があればそちらで書く。`--allow-format-upgrade` で新しい形式で書く）。システムの KiCad 8（apt）はそのまま残してある。

## まず見るもの

```
kicad-plus help        # 入口。ここから全部呼べる
kicad-plus patches     # 取り込んだ変更の一覧(出どころ・確認結果)
kicad-plus test        # 回帰試験と道具の動作確認(数十秒)
kicad-plus route --help  # 画面なしの配線・部品移動の命令一覧
```

## フォルダ

| 場所 | 中身 |
|---|---|
| `~/src/kicad-8.0.9/` | ソース（GitHub 公式ミラーの 8.0.9 タグ＋ローカル修正）。**動かさない**（ビルド設定が絶対パス） |
| `$KICAD_LOCAL_BUILD/` | ビルド結果。`kicad-plus rebuild` で差分ビルド |
| `patches/` | 番号付きパッチ 00〜08、`README.md`（来歴）、`bin/`（ラッパーの控え）、`notes/`（ビルド依存パッケージ一覧など） |
| `test/` | 回帰試験（`regress.sh`、`baseline/`、`steps/`、`tests/`） |
| `tools/` | Python の道具: `review.py`（`kicad-plus review`、まとめて確認）、`klint.py`（`lint`、回路図の点検）、`ksch.py`（`sch`、回路図の編集）、`ksim/`（`sim`、回路図から自動で組むシミュレーション。`ksim/README.md`。定格・モデルは `ksim/models/`、基板の寄生 L は `ksim/pcbpar.py`、例題は `ksim/examples/`）、部品: `sx.py`（S 式の読み書き）、`geo.py`（端子の座標）、`ngs.py`（libngspice） |
| `~/src/kicad-master/` | KiCad 開発版（10.99）のソース。2023-12 以降の履歴つき。取り込みの参考用（3GB。容量が要るなら消してよい。再取得は GitHub ミラーから） |
| `~/.local/bin/` | `kicad-plus`、`kicad-route`、`kicad-gerber`、`kicad-cli-plus`、`kicad-python` |

## 基板を改良するときの流れ（例）

```
# 0. 新しい版が来たら、まずまとめて確認(ERC・DRC・3D・前の版との差分・シミュレーション → 報告.md 1 枚)
kicad-plus review 新しい版フォルダ 前の版フォルダ --sim 手順.toml ... --out 確認報告/

# 0'. 何も無い所から: プロジェクト・回路図・基板(大きさを渡せば外形も)を作り、回路図に部品を置いて基板へ
kicad-plus new 試作/点滅 --width 60 --height 45
cat > 回路.txt <<'EOF'
add R1 10k Device:R at 101.6,81.28 1=VCC 2=OUT footprint=Resistor_SMD:R_0603_1608Metric
add R2 10k Device:R at 121.92,81.28 1=OUT 2=GND footprint=Resistor_SMD:R_0603_1608Metric
EOF
kicad-plus sch 試作/点滅.kicad_sch 回路.txt              # 端子=ネット の形で線とラベルが付く。書いたあとに ERC
kicad-plus pcbsync --in-place 試作/点滅.kicad_pcb        # 部品は基板の外に仮置き → route の place で置く

# 1. 現状を知る
kicad-plus drc 基板.kicad_pcb            # 違反・未配線・回路図との不一致の要点
kicad-plus erc 回路図.kicad_sch
kicad-plus lint 回路図.kicad_sch           # 定石からの外れ(外部の線の保護・ベース抵抗・向き・電源のコンデンサ)
kicad-plus render 基板.kicad_pcb iso       # 3D で見る
kicad-plus stats 基板.kicad_pcb            # 部品数・穴径など

# 2. 部品を動かし、配線する(手順は標準入力でも可)
kicad-plus route 基板.kicad_pcb 出力.kicad_pcb - --instructions 手順.md <<'EOF'
info R10
findspace R10 0.25                  # 置ける場所の候補(place 命令の形で出る。候補が無ければ NG)
place R60 auto                      # 候補のいちばん良い所へ置く(距離が同じなら今の向き。8 か所まで試す)
unroute R10.2
drag R10 1,0                        # シルクの文字も自動で逃がす(周りの文字も押し出す)
autoroute R10.2 C5.1                # ビア1個までの経路を自動で探す
optimize R10.2
check                               # その場で DRC
EOF

# 2'. 回路図を直したら基板へ反映(部品の追加・ネット・フットプリントの差し替え)→ 置いて配線
kicad-plus sch noconnect 回路図.kicad_sch A1.1,A1.D1/TX,A1.SDA/A4   # 使わない端子に未接続の印(番号か名前)
kicad-plus sch tidy 回路図.kicad_sch                                  # 部品を消したあとに残った、どこにもつながらないラベルと線を消す
kicad-plus sch set 回路図.kicad_sch H1-H4 --exclude-from-bom         # 取付穴を部品表から除く(下の注意)
kicad-plus pcbsync 回路図.kicad_sch 基板.kicad_pcb 同期後.kicad_pcb --swap
kicad-plus route 同期後.kicad_pcb - <<'EOF'                        # 基板の外に仮置きされた部品を置く
place R60 auto
place C12 auto
EOF
kicad-plus silkfix 入力.kicad_pcb 出力.kicad_pcb R12 D6     # 文字の重なりが残ったら

# 2''. 外形 → 配置 → ベタ → 配線 → スティッチ と段ごとに直すときは、1 つの基板を上書きしていく
#      (出力を省くか入力と同じ名前に。前の版は <基板のフォルダ>/.kicad-plus/backup/ に番号つきで控える)
kicad-plus finish outline 基板.kicad_pcb --round 2       # 部品を囲む大きさ。--width 60 --height 45 [--origin 100,100] なら決まった大きさ
                                                       # (外形がもうあれば止まる。作り直すなら --replace)
kicad-plus route 基板.kicad_pcb 配置.txt               # 出力を省くと上書き
kicad-plus finish zone 基板.kicad_pcb --net GND
kicad-plus finish zone 基板.kicad_pcb --net GND --pads J1.A1,J1.B12   # 橋の足りない端子（starved_thermal）だけ直結に。
                                                       # ベタ全体なら --connect solid（戻すのは --connect thermal）
kicad-plus autoroute 基板.kicad_pcb                    # DSN・SES・ログは .kicad-plus/autoroute/
kicad-plus finish stitch 基板.kicad_pcb --net GND
kicad-plus pcbsync 回路図.kicad_sch 基板.kicad_pcb --in-place
kicad-plus history 基板.kicad_pcb                      # 控えの一覧(番号・段・時刻)
kicad-plus undo 基板.kicad_pcb [番号]                  # 戻す(省くと 1 段前。戻す前の版は backup/undone/ に)
kicad-plus clean                                       # 終わったら .kicad-plus/ ごと消す

# 3. 前の版と比べる
kicad-plus fabdiff 前.kicad_pcb 出力.kicad_pcb 比較/   # 製造データを層ごとに(差分画像+場所の一覧)
kicad-plus renderdiff 前.kicad_pcb 出力.kicad_pcb      # 3D 画像の差分

# 4. 回路を確かめる(回路図から自動で SPICE 化。手順は TOML)
kicad-plus sim nets 回路図.kicad_sch                  # ネット名・端子の一覧
kicad-plus sim run 手順.toml --out 結果/               # 波形・測定値・ばらつき・版の比較・部品の定格チェック → 結果/結果.md
```

- `.kicad-plus/` には `.gitignore`（中身は `*`）を置くので、git の管理には入らない。出力に別の名前を渡すと
  前と同じ（入力は変えずに出力へ書き、`.kicad_pro` も横に写す）。
- **置き忘れに気づく**: `kicad-plus route` は終わりに、外形のある基板で部品の中心が外形の外にある部品（pcbsync が
  基板の右外に仮置きしたままの部品）を「未配置の部品」として一覧にし、できなかった操作か未配置があれば終了コード 1。
  未配置の部品の端子への `route`・`autoroute` は NG、ほかに未配置があれば最初の配線の段で大きく警告する。
  `kicad-plus autoroute`（Freerouting）は未配置があれば始めない（`--allow-unplaced` で構わず配線）。
- **ネット名の「/」**: 回路図の一番上の階層のネットは基板では `/GND` の形。`--net GND`・`--net /GND` のどちらでも当たり、
  読み替えたら「ネット GND は無いので /GND を使った」と言う（finish zone・stitch・widen、view、route の unroute・optimize、
  ksim の pcbpar）。
- **端子名の「/」**（D1/TX・SDA/A4 など）: KiCad の中では `{slash}` と書く（`unconnected-(A1-D1{slash}TX-Pad1)`）。
  pcbsync は前は見た目の「/」のままネットを作り、DRC の回路図との照合が未接続のこれらの端子だけ net_conflict を出した。
  今は KiCad と同じ書き方で作り、前の書き方の基板は `kicad-plus pcb update-from-schematic --in-place 基板` で名前だけ
  そろう（配線はそのまま）。drc・review は書き方だけの違いを net_name_spelling（参考）として分ける。
- **取付穴の footprint_symbol_mismatch**（「Exclude from bill of materials」の違い）: 取付穴のフットプリント
  （MountingHole:…）は「部品表から除く」が付いている。記号が「部品表に入れる」のままだと食い違う。
  直し方は記号を `kicad-plus sch set 回路図 H1,H2,H3,H4 --exclude-from-bom` にして、`pcbsync --in-place` で基板へ
  （KiCad の Mechanical:MountingHole の記号も部品表から除く設定）。`--exclude-from-board` は使わない:
  基板から除くと記号がネットリストから消え、基板の取付穴が「回路図に無い部品」になる。
  pcbsync は「部品表から除く」「実装しない(DNP)」を記号に合わせる（画面の F8 と同じ）。

## 3D モデル・機構・部品表・発注

```
# 3D モデル: 部品ごとの有無と、メーカーの STEP の割り当て
kicad-plus models 基板.kicad_pcb --all          # あり / 割り当て / 見つからない / なし
kicad-plus lint 回路図.kicad_sch                 # 同じ名前の基板があれば、点検の後ろに同じ一覧
kicad-plus models 基板.kicad_pcb --assign       # 割り当て表のモデルを基板に書き込む(控えあり)

# 機構(箱・FreeCAD)との受け渡し。形は docs/mech-bridge.md
kicad-plus mech export 基板.kicad_pcb --step --placeholder-boxes
kicad-plus mech import 箱の穴.json --board 基板.kicad_pcb

# 部品表(部品の欄から。別の JSON を持たない)
kicad-plus bom export 回路図.kicad_sch           # <名前>_部品表.xlsx と .csv
kicad-plus bom export 回路図.kicad_sch --check-urls --strict

# 発注
kicad-plus fab 基板.kicad_pcb 入稿.zip                  # -o 入稿.zip と同じ
kicad-plus fab 基板.kicad_pcb --name board --assembly --jlcpcb
```

発注前の確認: DRC の要確認のほかに、KiCad の DRC が何も言わない次の 3 つでも止まる。基板の外形の外に残った部品、
切り抜きの中に入った部品（外形の線が二重のとき）、古いベタ（塗り直すと DRC の結果が変わる）。前の 2 つは `kicad-plus drc` にも
`outside_board` として出る。パッドが 1 つでも基板の上にある部品（縁から口を出すコネクタなど）は数えない。

ドリルマーク: `kicad-plus fab` のガーバーは、基板の出力設定（`drillshape`）にかかわらず穴の印なし（設定が
「なし」以外でもそのまま作れる）。KiCad の画面のプロットもガーバーでは印なしに固定する。`kicad-cli pcb export gerbers
--board-plot-params` だけは本家の KiCad 10.0.6 では出力設定の印をそのまま入れる。改良版の kicad-cli-plus は
印なしに直した（パッチ 0109。本家の不具合の候補は `docs/issue-triage/local-findings.md`）。

割り当て表 `3dmodels.toml`（基板の隣）の書き方:

```toml
dirs = ["3d"]       # 品番(欄 MPN・型番など、無ければ値)と同じ名前の .step/.stp を探す(モデルが無い部品だけ)

[ref]               # 部品番号で
U1 = "3d/ABX00083.step"

[mpn]               # 品番で(大文字小文字は区別しない)
"ABX00083" = "3d/ABX00083.step"

[value]             # 値で。向き・位置を合わせるときは表の形で
"Arduino Nano ESP32" = { file = "3d/ABX00083.step", offset = [0, 0, 0], rotate = [0, 0, 90], scale = [1, 1, 1] }

[footprint]         # フットプリントで(* ? が使える)
"Module:Arduino_Nano*" = "3d/ABX00083.step"
```

3dmodels.toml の offset・rotate・scale（KiCad のフットプリントの 3D モデルの欄と同じ意味。KiCad の 3D の画面
`render_3d_opengl.cpp` と STEP の書き出し `step_pcb_model.cpp` の決まりに合わせ、書き出した STEP で確かめた）:

- 座標はフットプリントの座標（向き 0・表のまま）。原点はフットプリントの原点（モデルの原点をここに置く）。
  **mm、x は右、y は上（画面の y 下向きとは逆）、z は基板の面から上**。
- 当てる順: 1) `scale`（モデルの原点を中心に）→ 2) `rotate` の x → y → z の順に回す（度。回転の中心はモデルの原点
  ＝フットプリントの原点。KiCad は角度の符号を逆にして回すので、**z が正だと上から見て時計回り**。例: `rotate = [0, 0, 90]`
  でモデルの +x は画面の下を向く）→ 3) `offset` でずらす（回したあとに、回っていない座標の向きで足す。回転は
  ずらし方を変えない）→ 4) フットプリントの位置・向き・裏返しで基板に置く。
- 例: 10×4 mm のモデルに `rotate = [0, 0, 90]`・`offset = [3, 0, 0]` → 4×10 mm、中心がフットプリントの原点から右に 3 mm。

確かめ方: `kicad-plus mech check-models 基板.kicad_pcb [--all] [--json]` が、部品ごとにモデルの外形（XY の箱、置き方の
あと）が中庭（F.CrtYd、無ければ F.Fab）から辺ごとに何 mm はみ出しているか（左・右・上・下。+ は外、- は内）と
中心のずれを出し、はみ出し（> `--tol`、既定 0.5）・中心のずれ（> `--center-tol`、既定 1.0）・90° 回っているらしい
（縦横が入れ替わると合う）・大きさが桁違い（単位・拡大）に印を付ける（印があれば終了コード 1）。割り当て表の物も、
基板に書いてあるモデルも見る。モデルの外形は STEP の稜線（直線・円弧・B スプライン）の上の点と組立品の子の置き方で
測る（前は STEP の点を全部集めていて、縦の抵抗・ダイオードが「モデル 2.54×0」、電解コンデンサが大きく、ディスク
コンデンサが 90° 回って見える誤報が出た）。はみ出しは本物のことが多い: USB などの口を基板の縁から出すモジュール・
コネクタなら意図どおりなので、そのときは印を気にしなくてよい。

道筋はこのファイルからの相対か絶対。優先は ref → mpn → value → footprint → dirs。ref・mpn・value・footprint は
今のモデルがあっても置き換える。`render`・`step`・`mech export` はこの表を先に使い、それでも無い部品だけを
`--placeholder-boxes` の箱にする。取付穴（MountingHole）・フィデューシャル・テストポイント・ネットタイ・ロゴなど
胴体の無い部品は箱にしない（箱のボスとぶつかる φ6.95 の箱ができていた）。箱にしなかった部品は一覧に出る。

VRML（.wrl）のモデル: KiCad の STEP の書き出しは VRML を使えず、その部品は黙って抜ける（KiCad 8 の標準の
フットプリントは .wrl を指す）。`kicad-plus step`・`mech export` は同じ名前の `.step`/`.stp` を、同じフォルダ →
3D モデルのフォルダ（環境変数 `KICADn_3DMODEL_DIR`・`KISYS3DMOD`・本家の `/usr/share/kicad/3dmodels` の同じ道筋。
`${KICAD8_3DMODEL_DIR}` の指定でも、その変数が無い機械では `KICAD10_3DMODEL_DIR` などを探す）の順に探して差し替え、
無ければ VRML の座標の大きさの箱（高さは欄 Height → VRML の座標）にする。KiCad のまま（差し替えない）なら `--no-vrml-subst`。
`kicad-plus step` の終了コード: 0 = 書いた（差し替え・箱・抜けた部品は一覧に）、1 = 書いたが `--strict` で胴体の抜けた
部品がある、2 = 使い方の誤り、4 = 書けなかった（kicad-cli は、モデルが 1 つ読めないだけで書いたうえで 2 を返す）。

部品表の欄（大文字小文字は区別しない）: 型番（MPN・型番・品番・Manufacturer_Part_Number…）、メーカー、
購入先（Supplier・購入先・Vendor…）、購入先の品番（Supplier Part・通販コード・LCSC…）、URL（URL・購入URL・Link…。
Datasheet は使わない）、単価（単価・Price…。「¥120」「120円」「$0.35」も読む）、数量（1 部品で何個。無ければ 1）。
回路図で欄を足すには `kicad-plus sch` の `set R1,R2 MPN RC0603FR-0710KL` など。店のページは読みに行かない。

- `--instructions` の手順書は、端子名・折れ点の座標・ビアの位置を引いた順に書くので、
  KiCad の画面で人が同じ操作を再現できる。
- 回路図は `kicad-plus sch 入力 出力 手順`（値・欄・記号の差し替え・削除・直列挿入・部品追加・ラベル・注記・表題欄）。
  保存後に「接続の差」「部品表の差」「ERC」が出るので、意図どおりかその場で分かる。`--instructions` で画面用の手順書。
  1 つだけなら手順ファイルなしで: `kicad-plus sch noconnect 回路図 A1.1,A1.D1/TX`（端子は番号か名前、印は端子の接続点。
  印がもうある端子はそのまま、線やラベルでほかの端子とつながる端子は付けない。変わらなければファイルを書かない）、
  `kicad-plus sch set 回路図 H1-H4 --exclude-from-bom`（属性: `--exclude-from-bom`・`--exclude-from-board`・`--dnp`・
  `--exclude-from-sim`・`--exclude-from-pos-files` と、戻す `--include-in-bom`・`--include-on-board`・`--no-dnp`・
  `--include-in-sim`・`--include-in-pos-files`）、`kicad-plus sch set 回路図 R1 Value 10k`（欄）。
  どれも上書きで、前の版を `.kicad-plus/backup/` に控える（`kicad-plus undo 回路図.kicad_sch` で戻す）。`-o` で別の名前に、`--json` も。
  基板への反映は KiCad の画面で「回路図から基板を更新」(F8)。
  （細かい図の手直しは `tools/sx.py` と `geo.py` でスクリプトも書ける）
- シミュレーションのモデルはデータシートに当てはめた自作(`ksim/models/base.lib`、根拠つき)。
  メーカー配布のモデルがあれば `ksim/models/vendor/` に置いて差し替える。手順ファイルの書き方は `ksim/README.md`。
- 部品の定格は `ksim/models/ratings.toml`（出典つき）と、手順ファイルの `[ratings]`（`file =` で同じ形のファイル、`[ratings.ref.R5]` で部品番号ごと）。新しい部品は、データシートで確かめてから足す。
- `[corners]` で条件の総当たり(最悪の条件つき)、`[parasitics]` で基板の配線の L・R を入れた計算(`ksim/pcbpar.py`)。
  モデルが無くて外した部品は実行時に「！」で出るので必ず見る(TVS が外れたまま計算して誤った例あり)。

## 取り込んだもの（詳細は kicad-plus patches）

| # | 内容 | 出どころ |
|---|---|---|
| 00 | kicad-route（画面なし配線）＋ SWIG の thisown 参照数バグ修正 | 独自 |
| 01 | ルーターの不具合修正 19 件 | 9〜11 |
| 02 | `pcb drc --refill-zones --save-board` | 10 |
| 03 | DRC の JSON に位置と層 | MR !2780 |
| 04 | 部品移動時に線を迂回させて引き直す | MR !2188 |
| 05 | `pcb export stats` | 10 |
| 06 | `pcb render`（画面なしレイトレース） | 9 ＋ master a9ce9da55 |
| 07 | kicad-route の使い勝手（help/info/check/silk/指示書/シルク自動退避） | 独自 |
| 08 | `kicad-gerber`（info/diff/dirdiff）、fabdiff、renderdiff | 11 の gerber_diff を移植 |

見送り: pcb render の背景透過（RGBA 化の前提改修が要る）、MR !2788・!1687・!2326、ファイル形式が変わる 9 以降の機能全般。

## 最新版から機能を取り込むときのやり方

1. 取り込む前に `cd ~/src/kicad-8.0.9 && git add -N . && git diff > /tmp/snapshot.patch`（戻せるように）。
2. コミットを探す: `cd ~/src/kicad-master && git log --oneline -- <パス>`。MR は GitLab
   （`curl https://gitlab.com/kicad/code/kicad/-/merge_requests/<番号>.diff`）。
3. `git format-patch -1 --stdout <hash> | (cd ~/src/kicad-8.0.9 && git apply --check)` で当たるか見る。
   ルーターのように件数が多いときは patch-id で 8.0 系列と突き合わせる（`git log --cherry-pick` は遅すぎる）。
4. 9 以降の名前の読み替えがよく要る: `PNS_LAYER_RANGE`→`LAYER_RANGE`、C++20 の `contains()`→`count()`、
   `BooleanSubtract(x)`→`BooleanSubtract(x, SHAPE_POLY_SET::PM_FAST)`、`json_common.h`→`nlohmann/json.hpp`、
   `ARC_LOW_DEF_MM`→0.02、`VIATYPE::BLIND/BURIED`→`BLIND_BURIED`。
5. **ファイル形式を変える機能は入れない**（保存したファイルが KiCad 8 で開けなくなる）。
6. `kicad-plus rebuild` → `kicad-plus test` → システム版 kicad-cli と DRC/ERC を突き合わせ。
7. `patches/` に番号付きパッチと README の行を足す。

## ハマりどころ

- ビルドはメモリ 7GB なので `-j5` まで。フルビルドは約 22 分、差分なら数分。
- C: ドライブの実空きは約 20GB（WSL の df の 800GB 超は見かけ）。大きいものを入れる前に `df -h /mnt/c`。
- 開発版 KiCad（nightly）は apt では入らない（8 の PPA 版 OCCT とぶつかる）。10 以降の Docker 版は削除済み。
- 10 以降で保存したファイルは 8 で開けない（確認済み）。
- `kicad-cli-plus` は `KICAD_RUN_FROM_BUILD_DIR` と `KICAD8_*_DIR` が要る（ラッパーで設定済み）。
  ERC には cvpcb_kiface、3D モデル表示には s3d_plugin_vrml/oce/idf のビルドが要る。
- kicad-route 内の DRC(check) はライブラリ表を読まないので、ライブラリ照合は `kicad-plus drc` で。
- EXCELLON_IMAGE::LoadFile には EXCELLON_DEFAULTS を渡す（nullptr だと落ちる）。
- EDA_TEXT::GetTextBox() は回転を考慮しない。文字の外形は GetBoundingBox()。
- 自作コマンドは終了時の後片付けで落ちるので、保存・表示のあと `std::_Exit` で抜けている。
- `pkill -f <パターン>` は自分のシェルも止めるので使わない。
- ksim: モデルの無い部品は外れる(実行時の「！」を見る)。版によってネット名が変わる(/+3V3 と Net-(A1-3V3) など)ので、
  手順ファイルでは `{net:A1.17}` のように端子で指す方が版をまたいで使える。
- メーカーのサイトには curl を 403 で拒否するものがある(ボット対策)。
  データシートは Playwright のブラウザで開き、ページ内の fetch で取り出す。
