[English](README.md) | **日本語** | [简体中文](README.zh-CN.md)

# kicad-plus — 画面なしでも基板を扱える KiCad の改良版

（前の名前は **kicad-ja-plus**。前のコマンド名 `kicad-local`・`kicad-ja`・`pcbnew-ja`・`eeschema-ja` もそのまま使える）

KiCad に、次のものを足したものです。版は 2 つあります。

| 版 | 向いている使い方 |
|---|---|
| **10.0.6**（おすすめ） | 最新の安定版に合わせたもの。本家の MR から、製造データや DRC の不具合の修正も取り込んでいる。**画面が無いサーバーや CI、AI からもそのまま動く** |
| 8.0.9 | 直したファイルを KiCad 8 のまま使い続けたいとき |

足したもの:

- 画面を開かずに基板と回路図を扱う道具（配線・部品の移動・DRC/ERC・3D 画像・製造データの比較・回路の計算）
- KiCad 9〜11 や本家の MR からの機能と修正

**保存形式は、それぞれの版の本家の KiCad と同じ**なので、直したファイルはふつうの KiCad（10 または 8）でそのまま開けます。
ただし書き出す形式は土台の版のものです。10.0.6 版で KiCad 8 のファイルを書き直すと KiCad 10 の形式になり、KiCad 8 では開けなくなります（KiCad 8 のまま使うなら 8.0.9 版で。`pcb update-from-schematic` は古い形式の基板を書く前に止まり、環境変数 `KICAD_PLUS_BUILD_8` に 8.0.9 版の `build` フォルダがあればそちらで書きます）。

## ダウンロード

**最新版: [Releases の Latest](https://github.com/monyuonyu/kicad-plus/releases/latest)**（10.0.6 のおすすめ版。KiCad 8 形式のまま使う 8.0.9 版と前の版は [Releases](https://github.com/monyuonyu/kicad-plus/releases) の一覧に）。
Windows のインストーラーと zip、Linux（Ubuntu 24.04）の tar.gz があります。入れ方は下の「入れ方」を。

## できること

入口は `kicad-plus` 1 つです（`kicad-plus help` で一覧が出ます）。

```
kicad-plus drc 基板.kicad_pcb            # DRC の要点（種類ごとの件数と位置）
kicad-plus erc 回路図.kicad_sch
kicad-plus lint 回路図.kicad_sch          # 設計の定石からの外れ（外部の線の保護・ベース抵抗・電源のコンデンサ…）
kicad-plus render 基板.kicad_pcb iso      # 画面なしで 3D 画像
kicad-plus render 基板.kicad_pcb top,bottom,iso-hq   # 視点をカンマで並べて 1 回で（<基板名>_<視点>.png、視点ごとの時間）
kicad-plus step 基板.kicad_pcb --placeholder-boxes   # STEP。3D モデルの無い部品を一覧にし、外形の箱（高さは欄 Height）で代用（取付穴などは箱にしない）。
                                                    # VRML(.wrl)は同じ名前の STEP に差し替えるか箱に。書けたら終了コード 0（--strict で抜けがあれば 1）
kicad-plus models 基板.kicad_pcb --all    # 部品ごとの 3D モデル（あり・割り当て・見つからない・なし）。基板の隣の 3dmodels.toml でメーカーの STEP を割り当て、render・step はそれを先に使う
kicad-plus mech export 基板.kicad_pcb --step   # 箱（FreeCAD など）へ: 外形・取付穴・背の高い部品（高さは 3D モデルから）・コネクタ（差し込み空間つき）を JSON に、同じ原点の STEP も（docs/mech-bridge.md）
kicad-plus mech check-models 基板.kicad_pcb   # 3D モデルの外形と中庭の外形のずれ（3dmodels.toml の offset・rotate の確かめ）
kicad-plus mech import 穴.json --board 基板.kicad_pcb   # 箱から: JSON の外形と穴の位置・径で、基板の外形と取付穴を作る
kicad-plus stats 基板.kicad_pcb           # 部品数・穴径など
kicad-plus netlist 回路図.kicad_sch --json   # ネットリストを JSON に（部品・欄・端子の番号/名前/種類、ネットと端子）。基板ならパッドのネットから
kicad-plus drc 基板.kicad_pcb --strict    # DRC が「違反 0」でも見逃す 3 つ（ネットの無いパッド・ネットクラスより細い配線・古いベタ）も
kicad-plus why 基板.kicad_pcb             # 未配線の組ごとに「なぜ引けないか」（キープアウト・ほかのネットの銅・外形）を層ごとに
kicad-plus view 基板.kicad_pcb --drc --net GND   # 2D の図を注釈つきで画像に（ネットの強調・DRC の違反に番号）
kicad-plus autoroute 入力.kicad_pcb 出力.kicad_pcb   # 基板全体を Freerouting で自動配線し、ベタの塗り直しと DRC まで
kicad-plus finish outline|zone|stitch|islands|widen 入力 出力 ...   # 外形・ベタ・スティッチングビア・島の除去・電流から配線を太く

# 段ごとの作業は 1 つの基板を上書きしていける（出力を省く。前の版は .kicad-plus/backup/ に控え、途中の基板を散らさない）
kicad-plus finish outline 基板.kicad_pcb --round 2
kicad-plus finish zone 基板.kicad_pcb --net GND
kicad-plus autoroute 基板.kicad_pcb
kicad-plus undo 基板.kicad_pcb            # 1 段戻す（kicad-plus history で控えの一覧）
kicad-plus clean                         # 作業用フォルダ .kicad-plus/ を消す（中に .gitignore があるので git には入らない）

# 部品を動かし、配線する（手順は標準入力でも可）
kicad-plus route 基板.kicad_pcb 出力.kicad_pcb - --instructions 手順.md <<'EOF'
findspace R10 0.25                  # 置ける場所の候補（無ければ NG）
place R60 auto                      # 候補のいちばん良い所へ置く（距離が同じなら今の向き）
drag R10 1,0                        # 動かすと、つながった線は迂回して引き直し、シルクの文字も逃がす
autoroute R10.2 C5.1                # ビア 1 個までの経路を自動で探す
check                               # その場で DRC
EOF
# 終わりに、基板の外に残った部品（未配置）を一覧にする。失敗か未配置があれば終了コード 1
# （未配置の部品の端子へは配線しない。autoroute も未配置があれば始めない。構わず進めるなら --allow-unplaced）

kicad-plus new 試作/点滅 --width 60 --height 45     # 新しい設計（プロジェクト・回路図・外形のある基板）を作る
kicad-plus sch 回路図.kicad_sch 手順               # 回路図を画面なしで直す（保存後に接続と部品表の差・ERC。前の版は控える）
kicad-plus sch noconnect 回路図.kicad_sch A1.1,A1.D1/TX   # 使わない端子に未接続の印（番号か名前。接続点に。何度流しても同じ）
kicad-plus sch set 回路図.kicad_sch H1,H2,H3,H4 --exclude-from-bom   # 記号の属性（--exclude-from-board・--dnp、--include-in-bom などで戻す）
kicad-plus pcbsync 回路図 基板 出力                # 回路図の変更を基板へ
kicad-plus pcb update-from-schematic --dry-run --json 基板.kicad_pcb   # 同じことを kicad-cli 風に。--dry-run は変わる所だけ、書いたら DRC の照合まで
                                                  # （古い版の形式の基板は書かずに終了コード 3。KICAD_PLUS_BUILD_8 か --allow-format-upgrade）
kicad-plus fab 基板.kicad_pcb 入稿.zip         # 発注前の確認のあと、入稿の zip ファイル（-o 入稿.zip でも。ドリルマークは出力設定にかかわらず無し。
                                              # 終了コード 0/1 は zip あり、3 は確認で止めた、4 は失敗）
kicad-plus fab 基板.kicad_pcb --assembly --jlcpcb   # 実装用の部品表・実装位置と、JLCPCB の形の BOM・CPL も zip の隣に
kicad-plus bom export 回路図.kicad_sch     # 部品の欄（型番・購入先・URL・単価）から部品表を xlsx と CSV に。足りない欄の一覧（--check-urls で URL が開けるかも）
kicad-plus fabdiff 前.kicad_pcb 後.kicad_pcb 比較/  # 製造データを層ごとに比べ、差分画像と場所の一覧
kicad-plus sim run 手順.toml --out 結果/            # 回路図から自動で SPICE にして計算（ngspice）
kicad-plus review 新しい版 前の版 --out 確認/        # ERC・DRC・3D・差分・計算を 1 回で → 報告.md
```

`--instructions` を付けると、同じ操作を KiCad の画面で人が再現できる手順書も出ます。
**AI やスクリプトから使う**: drc・erc・why・view・stats・autoroute・finish は `--json` で機械が読める形を出し、drc・erc・why は要確認があれば
終了コード 1 を返します（文章を読み解かなくても、結果で次の判断ができる）。
`--net` などのネット名は、回路図の一番上の階層の印の「/」があってもなくても当たります（`GND` で `/GND` に。読み替えたらそう言う）。10.0.6 版は画面（DISPLAY）が無くても動きます。
詳しい使い方は [docs/guide.md](docs/guide.md)、道具は [tools/README.md](tools/README.md)、回路の計算は [tools/ksim/README.md](tools/ksim/README.md)。

## ほかのプログラムが直した所が、開いたまま見える（10.0.6 版）

エディタで開いている基板や回路図のファイルを、スクリプト・kicad-plus の道具・AI が書き換えると、その場で画面に入ります。
動いた部品は新しい場所へ滑り、増えた物は光り、消えた物は薄れて消えます。設定は要りません。

- 基板の変更は「元に戻す」1 回で戻せます。見ている場所と拡大はそのままです。
- 保存していない自分の変更があるときは、何も入れません。上の帯で「自分の変更を捨てて読み込む」を選べます。
- ほかのプログラムの変更の上に保存しようとすると、先に確かめます。

## 基板エディタの AI（10.0.6 版）

基板の下に「AI に頼む」の 1 行がいつも出ています。開いている基板について、調べものや修正を頼めます。
書いて Enter を押すか、上の道具の列の AI のボタン（星の印）を押すと、会話が上に広がります。Esc でたたみます。右端の「別の窓に出す」を押すと、会話が別の窓になります（場所と大きさは覚えます。中の「図面の下に戻す」で戻ります）。答えは書かれるそばから出て、表やコードもそのまま読めます。
要らなければ「…」から隠せます（「表示 → パネル」でまた出せます）。8.0.9 版は「表示 → パネル → AI Chat」で右に枠が出ます。

![基板の下で AI に頼む](docs/images/ai-bar.png)

- AI は開いている基板を読み、直します（10.0.6 は KiCad の IPC API、8.0.9 は KiCad の中の Python で）。**基板を変えるコードは、既定では実行する前に毎回、会話の中に中身を見せて確認します**。
  「…」の「AI のコードをたずねずに実行する」を入れると、確認を省けます（入れる時に注意が出ます。保存しないので、KiCad を閉じると毎回確認に戻ります。実行したコードはチャットに残ります）。
  実行した変更は「元に戻す」1 回で戻せ、エラーになった回の変更は取り消されます。
- DRC と画像は、基板の写しを保存して kicad-cli にかけます（開いている基板とファイルは変えません）。
- 使うのは **ご自身の Anthropic の API キー** です。最初に聞かれ、OS の鍵保管庫（Windows の資格情報マネージャーなど）に保存されます。
- **Windows 版と Linux 版（tar.gz）は、AI 用の Python と Claude Agent SDK を同梱しています**（`<KiCad>/ai-runtime`、Linux 版は `build/ai-runtime`）。準備もダウンロードも要りません
  （AI との会話そのものには、インターネットが要ります）。
- ソースからビルドしたときは、初めて開いたときに専用の Python の環境を作るかを聞かれます（Python 3.10 以降とインターネットが要ります）。
  手で準備するなら `python3 <KiCad の scripting>/kicad_ai/setup_ai.py`。
- KiCad の API サーバーが止まっていれば、有効にするかを聞かれます（設定 → プラグイン と同じもの）。

## 回路図エディタの AI（10.0.6 版）

回路図の下にも同じ 1 行があります。「この回路図の気になる点を教えて」「U3 のまわりに、足りないコンデンサがあれば足して」のように頼めます。使い方・API キー・隠し方は基板エディタと同じです。

![別の窓に出した AI。直す部品が図の上で光る](docs/images/ai-schematic.png)

- 選んでいる部品、部品の一覧、つながり、ERC、図の画像を見て答えます。**保存していない変更も含めて、いま開いている内容**を見ます。
- 変更は、まず回路図の写しの上で試します。**「すること・接続の変化・ERC の前後」を見せて、承認されたときだけ**開いている回路図に入れます。
  ほかの線や部品に重なる置き方は、見せる前に AI に差し戻します。承認を待つ間に回路図が変わったときも入れません。
- 入れた変更は「元に戻す」1 回で戻せます。保存はしません。
- できるのは、部品を足す・消す・動かす・差し替える、値や項目を直す、ラベルや電源の記号でつなぐ、注記と表題欄（開いているシートの物だけ）を直すこと。階層の下のシートも直せます（1 回の変更で 1 シート）。
  動かした部品とほかの部品との線は、ラベルでつなぎ直します。線を好きな形に引き直すことはできません。

仕組み（基板と回路図で共通）: 枠（`common/widgets/panel_ai_chat.cpp`）は会話の表示と承認だけを受け持ち、AI とのやり取りは別プロセスの仲介役
（`scripting/kicad_ai/bridge.py`）が行います。回路図の道具は `get_schematic`・`find_symbol`・`change`（承認つき）・`check`（ERC）・`render` の 5 つで、変更の中身は `kicad-plus sch` と同じものです。基板の道具は `get_board`（概要と選択）・`run_python`（kipy のコード。承認つき）・`check`（DRC）・`render`（画像）の 4 つです。

## 取り込んだ変更

版ごとに、出どころ（本家のコミットや MR）・その版に合わせた調整・確かめたことを書いています。

- [10.0.6](patches/10.0.6/README.md): このリポジトリの改良（画面なしの配線コマンド、DRC の JSON に位置と層、部品を動かすときの迂回、ガーバーの比較ほか）と、**本家の MR 11 件**（ODB++・IPC-2581 の製造データの誤り、回路図との整合チェックのバリアント対応、`--theme` にファイルほか）
- [8.0.9](patches/8.0.9/README.md): 00〜08（ルーターの修正 19 件、KiCad 9〜11 の機能の取り込みほか）
- [本家の issue と MR の仕分け](docs/issue-triage/README.md): 本家 KiCad で開いたままの issue と MR を全部読み、この改良版で直すか・見送るかを理由つきで記録した台帳（直したものは再現の手順つき）

ファイルの形式を変える機能は入れていません。

## 入れ方（Linux、ビルド済み）

Ubuntu 24.04（x86_64。WSL2 の Ubuntu も可）向けの tar.gz を、リリースに 10.0.6 と 8.0.9 の両方置いています
（`kicad-plus-<版>-linux-x86_64.tar.gz` と `.sha256`）。
中身は改良した kicad-cli・画面（`kicad`・`pcbnew`・`eeschema` ほか）・kiface・pcbnew の Python モジュール・アイコン・翻訳（日本語ほか）・
画面なしの道具、それに **AI チャット用の Python と Claude Agent SDK（`build/ai-runtime`）**、**Freerouting とそれ専用の Java（`build/freerouting`）** です。
**共通のライブラリも同梱しています**（`build/syslib`。10.0.6-plus.13・8.0.9-plus.10 から）。実行ファイルが `ldd` でたどれる
ライブラリは、GTK 3・wxWidgets・OpenCASCADE・libgit2 なども含めて全部入れ、名前で読み込む ngspice も足しています。
OS のものを使うのは、glibc の一式・C++ の実行時（libstdc++・libgcc_s）と、描画のドライバの部品（libglapi・libvulkan。
GL・EGL は glvnd の窓口だけ同梱し、ドライバの本体は OS のもの）だけです。`ldd` に出ないもの（GTK のテーマ・アイコン・
フォント・gdk-pixbuf の画像の読み込み部・GSettings のスキーマなど）も OS のものを使います。
本家の KiCad を入れていない Ubuntu 24.04 でも、展開するだけで kicad-cli・doctor・drc・stats・render・route が動きます（何も入れていないコンテナで確かめています）。
入っていないのは、Python 本体（`python3`。Ubuntu には最初から入っています）と、部品ライブラリ・3D モデルです。

1. （部品ライブラリ・3D モデル・回帰試験を使うなら）本家の KiCad を、**同じ系列の** PPA から入れる

   ```
   sudo add-apt-repository ppa:kicad/kicad-10.0-releases     # 8.0.9 なら ppa:kicad/kicad-8.0-releases
   sudo apt install kicad python3-numpy python3-matplotlib python3-pil
   ```

   入れなくても動きます。そのときは、ライブラリから部品を探す命令と、3D の画像の部品の胴体（`--placeholder-boxes` で外形の箱にできます）が使えません。

2. 好きな場所に展開して、`bin/` を PATH に入れる

   ```
   sha256sum -c kicad-plus-10.0.6-linux-x86_64.tar.gz.sha256
   tar xzf kicad-plus-10.0.6-linux-x86_64.tar.gz
   export PATH="$PWD/kicad-plus-10.0.6-linux-x86_64/bin:$PATH"
   kicad-plus help
   kicad-plus-10.0.6-linux-x86_64/package/check-linux.sh   # 中身と動作の確かめ（数十秒）
   kicad-plus test        # 回帰試験。全部 OK なら入れ方は正しい
   ```

3. 画面は `pcbnew-plus`（基板エディタ）・`eeschema-plus`（回路図エディタ）・`kicad-plus-gui`（プロジェクトマネージャー）で起動します
   （WSL2 は WSLg の画面に出ます）。Python からは `kicad-python -c "import pcbnew; print(pcbnew.Version())"`。

- KiCad を一度も起動していない環境では、先に `kicad-plus-gui` か本家の `kicad` を一度起動して初めの設定（ライブラリの表）を済ませます。
- 入口（`bin/`）は、展開した中の `build/` を自動で使います。ほかの場所の `bin/`（git で取ったこのリポジトリなど）から使うときは
  `export KICAD_LOCAL_BUILD=<展開した場所>/build` を設定します。
- `DEPENDS-apt.txt` は、同梱したライブラリと OS から使うライブラリの出どころ（apt のパッケージ名）の一覧です。
- `kicad-plus --version` で kicad-plus の版と、土台の KiCad・本家の KiCad の版を出します（`BUILD_INFO.txt` にも）。
- `kicad-plus test`（回帰試験）は、本家の KiCad の部品ライブラリ（`/usr/share/kicad` の symbols・footprints・3dmodels）が
  要る試験を、無ければ理由つきで飛ばします（`--` の行。NG にはしません）。全部を確かめるには、同じ系列の本家の KiCad を入れます。

全体の自動配線（`kicad-plus autoroute`）の [Freerouting](https://github.com/freerouting/freerouting) 2.4.1（GPL-3.0）と、
それだけを動かす最小の Java（Temurin 25 から jlink）も同梱しています（`build/freerouting/`。出どころと使用許諾は中の README.txt）。
Java の入っていない環境でもそのまま動きます。別の jar や java を使うときは `--jar`・`FREEROUTING_JAR`・`FREEROUTING_JAVA` で指定します。
Windows 版にも同じものが `<KiCad>\freerouting\` にあり、`<KiCad>\bin\freerouting.cmd`（スタートメニューの Freerouting）で起動できます。
ソースから作ったときは、Java 25 以降と Freerouting の jar を別に用意します（jar の場所は `--jar` か `FREEROUTING_JAR`）。

## 作り方（Linux）

1. ビルドに要るパッケージを入れる（Ubuntu/Debian。一覧は [patches/10.0.6/builddeps.txt](patches/10.0.6/builddeps.txt)）

   ```
   sudo apt install $(cat patches/10.0.6/builddeps.txt)     # 8.0.9 なら patches/8.0.9/notes/builddeps.txt
   ```

2. KiCad のソースを取ってきて改良を当てる（既定の場所は `~/src/kicad-<版>`）

   ```
   ./apply.sh 10.0.6        # または ./apply.sh 8.0.9
   ```

3. ビルドする（Ubuntu 24.04 で確かめた設定。8.0.9 なら 10.0.6 を 8.0.9 に読み替える）

   ```
   cmake -S ~/src/kicad-10.0.6 -B ~/src/build-10.0.6 -G Ninja -DCMAKE_BUILD_TYPE=Release \
         -DKICAD_BUILD_PNS_DEBUG_TOOL=ON -DKICAD_SCRIPTING_WXPYTHON=OFF -DKICAD_BUILD_I18N=OFF
   ninja -C ~/src/build-10.0.6 -j4 kicad-cli pcbnew_kiface eeschema_kiface cvpcb_kiface kicad_route kicad_gerber \
         pcbnew/_pcbnew.so s3d_plugin_vrml s3d_plugin_oce s3d_plugin_idf
   ```

   `KICAD_BUILD_PNS_DEBUG_TOOL=ON` は kicad_route（`qa/tools/pns/`）を作るために要ります。
   メモリ 7GB で `-j5` まで、フルビルドで 20〜30 分ほどです。インストールはせず、ビルドした場所から動かします
   （`bin/` の入口が `KICAD_RUN_FROM_BUILD_DIR` などを設定します）。

4. `bin/` を PATH に入れる（または `bin/` の中身を `~/.local/bin` に置く）

   ```
   export PATH="$PWD/bin:$PATH"
   kicad-plus help
   ```

   ビルドした場所は `KICAD_LOCAL_BUILD` で指定します（既定は `~/src/build-10.0.6`。8.0.9 なら `export KICAD_LOCAL_BUILD=~/src/build-8.0.9`）。
   ソースの場所を変えたときは `KICAD_LOCAL_SRC` を設定します。
   部品ライブラリ（フットプリント・シンボル・3D モデル）は、システムに入れた本家の KiCad（同じ系列）のもの（`/usr/share/kicad`）を使います。

## 試験

```
kicad-plus test        # = test/regress.sh（数十秒）
```

KiCad 8.0.9 に付いてくるデモの基板（pic_programmer）と回路図（interf_u）で、配線の手順を流して結果を基準（`test/baseline/`）と比べ、
道具ひとつずつの動作も確かめます。

## フォルダ

| 場所 | 中身 |
|---|---|
| `patches/10.0.6/` | KiCad 10.0.6 への改良（番号順のパッチ。本家の MR は作者の名前つき） |
| `patches/8.0.9/` | KiCad 8.0.9 への改良。`ALL-combined.patch` が全部をまとめたもの。番号付きのパッチは来歴の記録 |
| `bin/` | 入口（`kicad-plus`、`kicad-route`、`kicad-gerber`、`kicad-cli-plus`、`kicad-python`）と画面の起動（`pcbnew-plus`・`eeschema-plus`・`kicad-plus-gui`） |
| `tools/` | Python の道具（review・lint・sch・sim・pcbsync・silkfix ほか） |
| `test/` | 回帰試験 |
| `package/` | 配布物を作るスクリプト（`linux.sh`：ビルドした場所から tar.gz を作る、`check-linux.sh`：展開した物の確かめ） |
| `installer/` | Windows のインストーラー（NSIS） |
| `docs/guide.md` | 手引き（使い方の流れ、最新版から機能を取り込むやり方、ハマりどころ） |

## ライセンス

kicad-plus は個人による非公式の版で、KiCad の開発元とは関係がなく、その承認も受けていません。KiCad 本体は [kicad.org](https://www.kicad.org/)・[ソース](https://gitlab.com/kicad/code/kicad) へ。

GPL-3.0-or-later（KiCad と同じ）。KiCad 本体は KiCad の開発者によるもので、本家から取り込んだ変更の作者は各パッチに記録しています。
