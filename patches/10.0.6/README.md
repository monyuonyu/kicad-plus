# KiCad 10.0.6 への改良

元にしたもの: KiCad 10.0.6（`caf7377e`、[公式ミラー](https://github.com/KiCad/kicad-source-mirror)）。`../../apply.sh 10.0.6` が番号順に当てる。
ファイルの形式は 10.0 のまま（本家の KiCad 10 で開ける）。

## このリポジトリの改良（8.0.9 版からの移植）

| パッチ | 内容 | 10.0.6 での扱い |
|---|---|---|
| 0027・0029 | kicad_route（画面なしの押しのけ配線ルーター）と、その使い勝手（07） | 10.0 の中の仕組みに合わせた（`SetPgm()`、層ごとのビアの径と円弧の形、DRC の報告の型、`ResolveItem()` ほか）。**画面（DISPLAY）が無くても動く**ようにした（8.0.9 は GTK を初期化していた）。ルーターと基板の層の番号の変換を入れた（9.0 から番号が違う） |
| 0004 | SWIG の所有権の切り替えで型の対応表が壊れる不具合の修正（00） | そのまま（SWIG 4.2 でも同じ不具合がある） |
| 0005 | DRC の JSON に違反の位置と層（本家 MR !2780） | 10.0 の書き方に合わせた。本家の `drc.v1.json` が JSON として壊れていた（末尾のカンマ）のも直した |
| 0002・0006 | 部品を動かすとき、つながった線を迂回させて引き直す（本家 MR !2188） | 10.0 の迂回の処理の呼び方に合わせた |
| 0003・0024・0028 | kicad_gerber（ガーバーの情報と差分。KiCad 11 から） | 10.0 の多角形の処理に合わせ、画面なしで動くようにした |
| 0001 | ルーターの修正（本家 master 3b1c8e7ba） | 8.0.9 で取り込んだ 19 件のうち、10.0.6 に入っていなかった 1 件 |
| 0026・0030・0031 | MinGW（Windows）でビルドできるように: gEDA と Cadstar の読み込み（Windows のヘッダーの名前の置き換えを取り消す）、回路図の 3D マウスの部品に kicommon へのリンクを足す（MinGW のリンカは並び順で解決する） | 10.0.6 の Windows 版のビルドで見つけた |

## このリポジトリで足したもの（10.0.6 から）

| パッチ | 内容 |
|---|---|
| 0032 | 基板エディタの AI チャットの枠（Claude Agent SDK。IPC API で開いている基板を読み、直す。基板を変えるコードは毎回承認、1 回が「元に戻す」の 1 段）。使い方は [../../README.ja.md](../../README.ja.md) |
| 0033 | AI チャット: 同梱した部品の .pth を読む（Windows で SDK が使う pywin32 が、それで自分の場所を足す） | 10.0.6 の Windows 版のビルドで見つけた |
| 0034 | AI チャット: たずねずに実行する切り替え（既定は切、保存しない、入れる時に注意、実行したコードはチャットに残す）。承認の窓に「実行して、以後はたずねない」 | 利用者の希望（毎回の承認が手間） |
| 0035 | AI チャット: 「たずねずに実行」の確認の窓のボタンを、環境の言葉によらず「有効にする／やめる」に | 8.0.9 の試験で見つけた |
| 0036 | AI チャット: 長い行を仲介役へ書き切るまで繰り返す（64KB を超えると固まる）。ビルドの場所の kicad-cli の時は KICAD_RUN_FROM_BUILD_DIR を外さない | 8.0.9 の試験で見つけた |
| 0037 | AI チャット: やり取りの回数の上限（80）で止まったら知らせる。斜めの画像を少し引く | 8.0.9 の試験で見つけた |
| 0038 | AI チャット: check は回路図との照合をしていないと書く（照合したように見せない）。check の 1 行 1 件。角度は小数 3 桁 | 8.0.9 の試験で見つけた |
| 0039 | `kicad-cli pcb upgrade` が読めない基板で落ちる（本家 master の修正を持ってきた） | KiCad 全体のバグ探しで見つけた（Eagle の基板を取り込んでから upgrade） |
| 0040 | 0023 と一緒に入った試験（バリアントの照合）が 10.0 の BOARD_NETLIST_UPDATER と合わずコンパイルできない → 10.0 の形に直して無効にする | バグ探しの ASan ビルドで QA を作ったとき |
| 0041 | IPC-2581 の出力: 空の文字の節を消したあと、その消えた節を次の追加で読む（ASan: heap-use-after-free）。本家 master も同じ | KiCad 全体のバグ探しで見つけた（16 基板） |
| 0042 | `fp export svg`・`pcb export gerber` で、その種類に無い設定（SVG の精度など）を関係ない場所から読む。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、フットプリントのライブラリ 1006 件） |
| 0043 | 基板に載っていない物の裏返しで落ちる（旧形式の .mod の裏面のフットプリントを `fp upgrade`）。本家 master [6a26ce9d](https://gitlab.com/kicad/code/kicad/-/commit/6a26ce9d) の一部を持ってきた | KiCad 全体のバグ探しで見つけた（ASan: SEGV） |
| 0044 | `pcb export stats` の線どうしの最小の間隔を調べるところで整数があふれ、間隔が正しく出ないことがある。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、1000 基板以上） |
| 0045 | Altium のバイナリの読み込み: 詰めて並んだ値を、境界の合わない場所から直接読む（memcpy に）。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、約 350 件） |
| 0046 | Eagle の取り込み（画面なし）: 対応する層の無い物を「UNDEFINED」層に置き、取り込んだ基板が開けない。本家 master [ec6d46d3](https://gitlab.com/kicad/code/kicad/-/commit/ec6d46d38db72d02798524f1c630a9c1d17d91b3) を持ってきた | KiCad 全体のバグ探しで見つけた（Eagle の基板 141 件が読み直せなかった） |
| 0047 | ガーバーを図形にするとき、消す側（%LPC%）の図形が続くと 1 個ごとに引き算して、大きなシルクで 5 分以上かかる（まとめて 1 回に。1 秒未満）。本家 master（kicad-cli gerber）も同じ | KiCad 全体のバグ探しで見つけた（kicad_gerber info の時間切れ） |
| 0048 | Eagle の回路図の取り込み: 円弧の半径を int で 2 乗して、半径およそ 4.6 mm を超えるとあふれる。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、Eagle の .lbr のシンボル） |
| 0049 | ゾーンの網目の線の中点を 64 ビットで（外形が約 1 m より遠くまであるとあふれる）。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、29 基板） |
| 0050 | 座標の端に近い箱の Inflate で `-2 * dx` と位置の引き算が int であふれる（SVG の出力）。本家 master [6eaa6bba](https://gitlab.com/kicad/code/kicad/-/commit/6eaa6bba6c5c1a860f617b75fd81af154bac0bcc) を持ってきた（点との距離の誤りも一緒に直る） | KiCad 全体のバグ探しで見つけた（UBSan、box2.h、`fp export svg`） |
| 0051 | 押しのけ配線で円弧を引きずるときの接線の端の長さを int の掛け算で出してあふれる。本家 master [698e51a5](https://gitlab.com/kicad/code/kicad/-/commit/698e51a5dcda8c0fdfb7ce0795a7af56f9d9fb4c) を持ってきた | KiCad 全体のバグ探しで見つけた（UBSan、qa_pcbnew PNSDragArcRejectsNear180） |
| 0052 | 中心のまわりの回転（RotatePoint）で、中心との差と戻しの足し算が int であふれる（座標の両端にある点と中心）。64 ビットで計算して int に収める。収まる値では結果は前と同じ。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、trigo.cpp、ガーバー・ドリル・位置・IPC-2581・ODB++・SVG・`fp upgrade`） |
| 0053 | 図形の円弧: 角度・中点の向き・外形の箱を出すところで、中心との差や半径の足し算が int であふれる（ほぼまっすぐな円弧は中心がとても遠い）。double で引き、箱の端は int に収める。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、eda_shape.cpp、ガーバーなど 9 種） |
| 0054 | 沿面距離の DRC: 遠く離れた 2 点の差を int で取ってから角度・距離にしていてあふれる。double で引く（中心どうしの距離の丸めは前と同じ）。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、DRC と qa_pcbnew の Creepage の試験） |
| 0055 | kimath の図形: 線への投影・多角形の内外の判定・円弧どうしの最近点・円の箱・くびれの判定・円と線の交点で、INT_MAX より離れた点の差や和があふれる。64 ビット（積が入らない所は double）に。収まる値では前と同じ道を通る。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、DRC・ゾーンの塗りつぶし、qa_kimath でも 2 件） |
| 0056 | プロッタ: 出力の原点から遠い物の座標を int で引いてから倍率を掛けていてあふれる。double で引く。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、`fp export svg`） |
| 0057 | Eagle の基板の取り込み: 多角形の円弧の中心との差と、中心への足し戻しが int であふれる。double／64 ビットで計算して int に収める。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、Eagle の基板の取り込み） |
| 0058 | `pcb export stats` の線どうしの最小の間隔: 全部の組を図形の当たり判定で比べ、相手の図形も組ごとに作り直していて、大きな基板で 10 分を超える（0044 の後は全部の組を測るので）。図形と箱は 1 回だけ作り、箱どうしが今の最小より離れた組は飛ばす（図形は箱より近づけないので結果は同じ） | KiCad 全体のバグ探しで見つけた（`pcb export stats` の時間切れ） |
| 0059 | 単体試験の未定義動作 3 つ: 列挙型に範囲外の -1 を入れる（test_property）、配線の設定なしでフットプリントを引きずり null を読んで落ちる（PNSComponentDraggerBasicDrag、SIGSEGV）、基板の無いライブラリのフットプリントで FootprintNeedsUpdate を呼び null の BOARD& を作る（Altium・CADSTAR・Eagle の取り込みの試験） | KiCad 全体のバグ探しで見つけた（UBSan、qa_common・qa_pcbnew） |
| 0060 | 沿面距離の DRC: 重なった 2 つの円（基板の丸い切り欠きなど）の間に、存在しない接線を作る。平方根が NaN になり、その点が INT_MIN の節になって、後の計算が軒並みあふれる。在る接線だけ作る。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、qa_pcbnew の CreepageOverlapping の試験 2 つ） |
| 0061 | 円の最近点（CIRCLE::NearestPoint）: ほぼまっすぐな円弧の遠い中心との差を int で取ってあふれる。収まらないときは double で。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、DRC・DRC の塗り直し） |
| 0062 | `pcb export stats` の線どうしの最小の間隔（0058 の続き）: 箱で絞っても全部の組を見ていて、線 2 万 6 千本の基板で 16 秒（検査つきのビルドでは 3 分を超える）。箱の左端の順に並べ、今の最小より右に離れたら打ち切る。結果は同じ | KiCad 全体のバグ探しで見つけた（`pcb export stats` の時間切れ、0058 の後も残った） |
| 0063 | 回路図のシートの道筋（SCH_SHEET_PATH::Path()）の後回しの記憶を、接続の計算の並列の処理が同時に作り直してメモリを壊す（ASan: heap-buffer-overflow）。本家 master [525fc9ef](https://gitlab.com/kicad/code/kicad/-/commit/525fc9ef9) を持ってきた | KiCad 全体のバグ探しで見つけた（qa_eeschema Issue22864AlignSheetPins、たまに起きる） |
| 0064 | 図形の移動（BOX2・SHAPE_LINE_CHAIN・SHAPE_ARC の Move）: 座標の端に近い物をさらに外へ動かすと int であふれて反対側へ回り込む。64 ビットで足して int に収める。収まる値では同じ。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、旧形式 .mod の `fp export svg`） |
| 0065 | 線分と点の 2 乗の距離（SEG::SquaredDistance）: 差が 2^31 以上だと内積が 64 ビットに入らない。そのときは double で測り、64 ビットの最大で止める。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、DRC） |
| 0066 | 文字: 座標の端に近い位置の文字で、カーソルの送り・行の位置の計算が int であふれる。64 ビットで計算して int に収める（丸めは同じ）。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、`fp export svg`） |
| 0067 | プロットの対話用の層: 出力の原点が INT_MIN のとき、その符号反転があふれる。64 ビットで反転して収める。本家 master も同じ | KiCad 全体のバグ探しで見つけた（UBSan、`fp export svg`） |
| 0068 | kicad-cli: 引数の誤り(知らないオプションなど)を、長い使い方の表示のあとにもう一度、標準エラーに「Error: …(何もしていない、終了コード 1)」と出す。ドリルの書き出しに知らないオプションを渡し、ファイルが出ないことに気づきにくかった | TMC アシスト台車基板のセッションの報告 |
| 0069 | ERC の JSON の報告の位置を回路図の単位で出す（基板の単位で計算していて 100 分の 1 になっていた。文字の報告は正しかった。本家 10.0.8 では直っている） | ProbePower の取り込みの依頼（ERC にネット名を出す件で見つけた） |
| 0070 | kicad_route: ルーターで動かせない部品（USB4105 など自分のパッドと穴が近い物）を、つながる線が無く置き先が空いていれば（findspace と同じ確かめ）そのまま動かす | ProbePower の取り込みの依頼（J_USB を縁へ） |
| 0071 | kicad_route: 終わるときに入力のプロジェクトのロック（~名前.kicad_pro.lck）を外す（`_Exit` でデストラクタを飛ばすので残っていた）・無い部品/端子を「部品 R999 が基板に無い」「R10 に端子 9 が無い」と言う（前は「ネットが見つからない」）・help の「KiCad 8 の…(KiCad 8 形式で保存)」を 10 に | 試用レポート 2026-12 の K6・K10（docs/trial-report-2026-12.md） |
| 0107 | kicad_route: 終わりに基板の外に残った部品（未配置）を一覧にし、失敗か未配置があれば終了コード 1（前は失敗が 3、未配置は 0 で、自動の流れが気づかずに配線へ進んだ）。未配置の部品の端子への route・autoroute は NG、ほかに未配置があれば最初の配線で大きく警告。候補 0 の findspace は NG。`place <部品> auto [刻み] [範囲]` で findspace のいちばん良い候補へ（距離が同じなら今の向き） | 現場の基板の報告（2026-12-09。7 個が置かれないまま自動配線へ） |
| 0108 | kicad_route: unroute・optimize のネット名を、先頭の「/」（回路図の一番上の階層の印）の有無と {slash} の書き方の違いを許して探し、読み替えたらそう言う（GND で /GND に当たる） | 現場の基板の報告（2026-12-09。finish stitch --net GND が「ネットが無い」） |
| 0109 | kicad-cli: `pcb export gerbers --board-plot-params` でも、ガーバーにはドリルマークを入れない（画面のプロットの窓と、--board-plot-params なしの書き出しと同じ）。基板の出力設定に PDF 用の「小さい印」が残っていると、銅箔・レジストの全層に穴の印が入っていた。本家の不具合の候補（docs/issue-triage/local-findings.md） | 現場の基板の報告（2026-12-09。出力設定に drillshape 1） |
| 0110 | kicad_route: 手順の値を実行の前に確かめる。数でない値・負の幅・無い層・知らない配線の仕方・細かすぎる findspace は、わけを言って終了コード 2（落ちる・終わらない・黙って通る、のどれかだった）。違うネットの端子どうしと、外形の外の点も言う。`describe` に部品の名前・外形・文字を出す | 初めて使う人の目での試用（2026-12-22） |
| 0111 | kicad_route: 届かない・動かせない・置けないとき、わけ（近くの銅、何も無い終点、基板の範囲）を言う。基板に無い内層は断る。座標を指定したコネクタは縁からはみ出してよい。1 つもできなければ書かず、書けなければ終了コード 4 | 初めて使う人の目での試用（2026-12-22） |
| 0112 | kicad_gerber: ガーバーでもドリルでもないファイルを、空の層として読まずに、わけと終了コード 2 で断る | 同上 |
| 0113 | kicad_route: 同じ番号のパッドがいくつもあるときは近い方へ。部品番号は部品のそばに。基板の外に残った部品は配置の目安に数えない | 同上 |
| 0114 | kicad-cli: `pcb drc`・`sch erc` は、基板・回路図が使っているライブラリだけを読む。前は標準のライブラリを毎回全部読んでいて、10 部品の基板でも 6〜13 秒かかった（見本 25 件の合計 207 秒 → 52 秒、結果は全部同じ） | 2026-12-22、重い基板で全部の命令を測って |
| 0115 | kicad_gerber: `dirdiff` は中身の同じ層の差をとらず、違う層の計算も 1 回だけにする（24 秒 → 12 秒、結果は同じ） | 同上 |
| 0116 | 多角形の計算（同梱の Clipper2）: 水平な辺どうしの「つながり」の記録が古くなって落ちる不具合の修正（格子にそろった四角形の集まりの 40 件に 1 件で落ちた）。穴の多いベタで、水平な切れ目ごとに輪郭を端から全部たどっていたのを、高さで引くように（28 万回の判定を新旧で突き合わせて違い 0） | 同上。試験は qa_kimath の SimplifyRectanglesOnGrid |
| 0117 | ベタの三角形分割の前の整理: 点の内外を、輪郭全体ではなく近くの辺だけで判定する | 同上 |
| 0118 | 円弧と線の当たり判定: 遠い線は箱だけで断る（400 万件を新旧で比べて違い 0） | 同上 |
| 0119 | DRC: まっすぐ向き合った 2 枚のベタのすき間がクリアランスより狭くても、塗りの箱どうしが触れないと見逃していた。箱をクリアランスだけ広げて調べる。ベタどうしの比較も速く。0114〜0119 で、70 MB の基板の DRC が 126 秒 → 29 秒 | 同上。試験は test/zone_gap.py |
| 0120 | STEP・GLB などの書き出し: 部品の 3D モデル（STEP）を読んで形を整えた結果を、キャッシュ（`step_models`）に取っておく。元のファイル・OCCT の版・精度が変われば読み直す。60 日使わなければ消える。組み立ての形をまとめ直すのも、部品ごとでなく最後の 1 回に。70 MB の基板の STEP が 44 秒 → 2 回目から 21 秒。形と色は前と同じ（数の差は最大で 1e-16 ほど） |
| 0121 | ベタの塗り（穴のある形を 1 本の輪郭につなぐところ）: 穴ごとに全部の辺を見ていたのを、穴の高さにある辺だけに。穴 1 万個の形で 0.58 秒 → 0.03 秒、70 MB の基板の塗り直しつき DRC が 84.5 秒 → 75 秒。ランダムな多角形 4000 個と、その基板の指摘 446 件が前と同じ |

バグ探し（回 39090891417 から 39129160714 まで）で見つけて、直していないもの:

- 時間切れ（どれも結果は正しく、重いだけ）: 大きな面付けの基板の DRC・DRC の塗り直し・STEP（ergosnm_plate_panel）、Eagle の大きな基板の DRC の塗り直し・ODB++、旧形式の大きなシンボルのライブラリの `sym upgrade`（opendous.lib）、大きなペーストのガーバーの `gerber info`。
- 単体試験 DRCUnconnectedItemsExclusionsSaveLoad: 一時のプロジェクトの保存（SaveProjectAs）がファイルを作らない。プロジェクトが読み取り専用で開かれている（鍵のファイル）ように見えるが、原因は突き止めていない。サニタイザとは関係ない。

8.0.9 で取り込んだ残りのもの（ルーターの修正 18 件、`drc --refill-zones`、`pcb export stats`、`pcb render`）は 10.0.6 に元から入っている。

## 本家の MR から取り込んだもの

オープンの MR 97 件から、下書きを除く 85 件を調べ、10.0.6 に当たって効果があり、レビューで問題を指摘されていないものを選んだ。作者の名前はパッチに残している。

| パッチ | MR | 内容 |
|---|---|---|
| 0007〜0013 | [!2562](https://gitlab.com/kicad/code/kicad/-/merge_requests/2562) | ODB++ の層の属性に必須の `UNITS=` が無い（規格違反） |
| 0014 | [!2665](https://gitlab.com/kicad/code/kicad/-/merge_requests/2665) | IPC-2581: テンティングしないビアのマスク開口にマスク拡張量を足す |
| 0019 | [!2668](https://gitlab.com/kicad/code/kicad/-/merge_requests/2668) | IPC-2581: 穴のあるパッドの形が円に潰れる |
| 0020 | [!2667](https://gitlab.com/kicad/code/kicad/-/merge_requests/2667) | IPC-2581: 塗りつぶした矩形に線を描かない（規格 3.5.9.14） |
| 0023・0025 | [!2770](https://gitlab.com/kicad/code/kicad/-/merge_requests/2770) | DRC の回路図との整合チェックが、選んだバリアントを見ていない（DNP・部品表の除外・欄の誤検出と見逃し）。`kicad-cli pcb drc --variant` にも効く。10.0 に無い部分（シミュレーションからの除外の比較）は外した |
| 0021 | [!2555](https://gitlab.com/kicad/code/kicad/-/merge_requests/2555) | kicad-cli の `--theme` に色のテーマのファイルを直接渡せる |
| 0022 | [!2752](https://gitlab.com/kicad/code/kicad/-/merge_requests/2752) | 3D ビューアの不具合 3 件（細い円弧で消えた一時オブジェクトを指したまま、ほか） |
| 0015 | [!2673](https://gitlab.com/kicad/code/kicad/-/merge_requests/2673) | Altium のシンボル: 複数の実装があるとフットプリントの絞り込みが上書きされる |
| 0016 | [!2810](https://gitlab.com/kicad/code/kicad/-/merge_requests/2810) | プラグインとコンテンツの管理でデザインブロックを入れられない |
| 0017 | [!2605](https://gitlab.com/kicad/code/kicad/-/merge_requests/2605) | シートのファイル名に `file://` が付いて誤ってエラーになる |
| 0018 | master [1c16bd375](https://gitlab.com/kicad/code/kicad/-/commit/1c16bd3753ef686043149428dbd3936ac82e7b7f) | フットプリントの独自の層を、THT のパッドが塞ぐ（[!2630](https://gitlab.com/kicad/code/kicad/-/merge_requests/2630) の代わりに、本家に入った修正を使う） |

見送ったもの: ゾーンの塗りつぶしや保存の順番が本家の KiCad と変わるもの（!2662、!2481）、レビューで問題を指摘されているもの（!2786、!2380、!2377 ほか）、ファイルの形式が変わるもの、大きな新機能。

## 本家の issue の仕分けから直したもの（2026-12）

本家で開いたままの issue 1,862 件と MR 36 件を読んで仕分けた（`docs/issue-triage/`）うち、10.0.6 で起きていて直せたもの。
本家のコミットや MR から持ってきたものは作者の名前をパッチに残している。それぞれの再現（本家 10.0.8・直す前・直した後で走らせた）は `docs/issue-triage/repro/`。

| パッチ | 内容 | issue・元 |
|---|---|---|
| 0072 | Specctra のセッション（.ses）を読み込んだ後、動いたフットプリントの表示の箱を更新する（画面を動かすと部品が消えた） | MR [!2904](https://gitlab.com/kicad/code/kicad/-/merge_requests/2904)（作者のまま） |
| 0073 | DRC: skew と via_count の違反の印に、違反したつながりの要素が全部載る（最後の 1 本だけだった） | [#26240](https://gitlab.com/kicad/code/kicad/-/issues/26240) |
| 0074 | IPC-2581: 欄の制御文字（データシートから貼った U+0002 など）を空白にする（XML として読めないファイルになった） | [#26218](https://gitlab.com/kicad/code/kicad/-/issues/26218) |
| 0075 | KiCad の外の Python から `pcbnew.WriteDRCReport()` を呼ぶと落ちる（ライブラリとの照合の試験を、PGM が無いときは飛ばす） | [#25755](https://gitlab.com/kicad/code/kicad/-/issues/25755) |
| 0076 | Linux の AppImage で API のプラグインの venv が作れない（PYTHONHOME/PYTHONPATH を外す） | MR [!2617](https://gitlab.com/kicad/code/kicad/-/merge_requests/2617)（作者のまま）、[#24484](https://gitlab.com/kicad/code/kicad/-/issues/24484) |
| 0077 | STEP: 20 層以上の基板でバックドリルの範囲の層を誤る（層の番号を層の数と比べていた）。試験 StepExporterBackdrillSpanUsesCopperOrder | MR [!2774](https://gitlab.com/kicad/code/kicad/-/merge_requests/2774) の 2 本目だけ（作者のまま。64 層の本体は取り込まない） |
| 0078 | ルーター: 置いている途中のビアにも穴と穴の間隔の規則を効かせる | 本家 master d1191971d1（作者のまま）、[#24142](https://gitlab.com/kicad/code/kicad/-/issues/24142) |
| 0079 | `kicad-cli pcb export dxf --exclude-value` が逆に効く（値を出さない指定で値だけ出た） | 本家 master 81b87abba1（作者のまま） |
| 0080 | 「ライブラリからフットプリントを更新」でバリアント（DNP など）とユニットの情報が消える | 本家 master 5ce771499f（作者のまま）、[#26239](https://gitlab.com/kicad/code/kicad/-/issues/26239) |
| 0081・0082 | ジョブセットの出力名の `${VARIANT}` が置き換わらない。0082 はうちの直し: 本家の修正がジョブのバリアントをプロジェクトのテキスト変数に書き込む（画面で走らせた後に保存すると .kicad_pro に残りうる）のを別の入れ物にし、本家の修正で効かなくなった `pcb export pdf` の `--define-var` を戻した | 本家 10.0 e9ce3b8b52（作者のまま）、[#24373](https://gitlab.com/kicad/code/kicad/-/issues/24373) |
| 0083 | EasyEDA Pro: 空行や最後の改行のあるファイルが読めない（空行を null のレコードにして例外で止まった） | [#25817](https://gitlab.com/kicad/code/kicad/-/issues/25817) |
| 0084 | SPICE のネットリストのネット名の `'` `{` `}` を `_` にする（ngspice が式として読んで止まった） | [#25640](https://gitlab.com/kicad/code/kicad/-/issues/25640) |
| 0085 | STEP: 先頭に長いコメントのあるメーカーの STEP を STEP と見分ける（3D モデルが読まれなかった） | [#25610](https://gitlab.com/kicad/code/kicad/-/issues/25610) |
| 0086 | 図枠の文字でプロジェクトのテキスト変数が別の変数を含むとき、展開し直す | [#25426](https://gitlab.com/kicad/code/kicad/-/issues/25426) |
| 0087 | 当たり判定: 中心が四角の中にある円の「実際の距離」を 0 にする（DRC の報告の値が誤った）。別のネットのこうした重なりは、DRC が clearance でなく shorting_items（ショート）として出すようになる | [#25805](https://gitlab.com/kicad/code/kicad/-/issues/25805) |
| 0088 | 当たり判定: 半径のとても大きい円弧と線分で、遠い線分も接していると出る（DRC の偽の違反） | [#25803](https://gitlab.com/kicad/code/kicad/-/issues/25803) |
| 0089 | 当たり判定: 円弧を四角の輪郭でなく中身と比べる（パッドの中で終わる円弧の線が未接続と出た） | 本家 master 9959608ea0（作者のまま）、[#25395](https://gitlab.com/kicad/code/kicad/-/issues/25395) |
| 0090 | 同じサブシートを何度も使ってバスをつなぎ替えると、バスの鎖が切れる | 本家 10.0 fe98594f54（作者のまま、10.0.7 から入っている）、[#24931](https://gitlab.com/kicad/code/kicad/-/issues/24931) |
| 0091・0106 | XML のネットリスト（旧来の BOM の道具の元）が、選んだバリアントに従う。0106 はうちの直し: 本家の修正は部品ごとの `<variants>`（基との違い）を BOM のネットリストから消すが、KiCad 10 の XML の形を変えないよう残した（バリアントを選ばないときの出力は前とバイト単位で同じ） | 本家 master c903f9aba6（作者のまま） |
| 0092 | XML のネットリストが 1 つのネットのピンの数の 2 乗の時間になる（出力は同じ） | [#26244](https://gitlab.com/kicad/code/kicad/-/issues/26244) |
| 0093 | `kicad-cli sch export python-bom --variant`（0091 が要る） | [#25180](https://gitlab.com/kicad/code/kicad/-/issues/25180) |
| 0094 | 部品位置のファイル: 値や参照番号のタブと改行を空白にする（行が割れた） | [#26154](https://gitlab.com/kicad/code/kicad/-/issues/26154) |
| 0095 | ODB++: マスクやペーストだけのパッド（銅も穴も無い）を部品のピン（toeprint）に入れない | [#26184](https://gitlab.com/kicad/code/kicad/-/issues/26184) |
| 0096 | 倍率を付けた PDF の部品のリンクの範囲がずれる | 本家 master 0c3cf23c1e（作者のまま）、[#24453](https://gitlab.com/kicad/code/kicad/-/issues/24453) |
| 0097 | EasyEDA Pro: 基板外形の層の塗り（スロットの領域）を Edge.Cuts の図形にする（ゾーンになって基板を切り抜かなかった） | [#18665](https://gitlab.com/kicad/code/kicad/-/issues/18665) |
| 0098 | P-CAD: 裏面の部品の文字を裏返し、部品の位置へ動かす（表のシルクの、部品と別の所に残った） | [#26229](https://gitlab.com/kicad/code/kicad/-/issues/26229) |
| 0099 | 元に戻す・やり直すで、パッドとビアの「ゾーンがつながる層」の記録が消える | [#25879](https://gitlab.com/kicad/code/kicad/-/issues/25879) |
| 0100 | IPC API: 多角形を書き戻すと、繰り返した閉じの点が消える（ライブラリとの不一致が出た） | [#25889](https://gitlab.com/kicad/code/kicad/-/issues/25889) |
| 0101 | プロジェクトのネットクラス Default に線の太さが無いと、接続点が置けない | 本家 master c8eab111b6（作者のまま）、[#25344](https://gitlab.com/kicad/code/kicad/-/issues/25344) |
| 0102 | テンプレートから作るとき、保存先の途中のフォルダ名がテンプレートの名前と同じだと別の場所に書く | [#25250](https://gitlab.com/kicad/code/kicad/-/issues/25250) |
| 0103 | ジョブセットの部品位置で両面を 1 つのファイルにすると、設定した名前に「-all」「-pos」が付く。**振る舞いの変化**: 1 つのファイルのジョブは、設定した名前どおり（`名前.pos`、前は `名前-all.pos`）に出る。名前を設定していないときと表裏を別にするときは前と同じ | [#22818](https://gitlab.com/kicad/code/kicad/-/issues/22818)・[#20634](https://gitlab.com/kicad/code/kicad/-/issues/20634) |
| 0104 | ジョブセットの回路図のプロットが、プロジェクトの「交差の飛び越し」の設定に従う（プロットの画面と同じ）。**振る舞いの変化**: `kicad-cli sch export pdf/svg` なども、プロジェクトで飛び越しを設定していれば `--draw-hop-over` なしで描く | [#25861](https://gitlab.com/kicad/code/kicad/-/issues/25861) |
| 0105 | 読めない（JSON が崩れた）設定のファイル（ジョブセットなど）を、既定の中身で上書き・削除しない | [#23141](https://gitlab.com/kicad/code/kicad/-/issues/23141) |

直す下書きを作ったが取り込まなかったもの（理由は `docs/issue-triage/` の表）: #23729（壊れたフットプリントのファイルを黙って飛ばす。エラーが見えなくなる）、#19870（IPC API の未実装の応答を変えるだけ）、#26073（IPC API の RunAction。動いている PCB エディタで確かめていない）。

## 確かめたこと

- `test/regress.sh`（配線の手順 5 つと道具の確認 15 個）が、画面なし（DISPLAY なし）で全部 OK（Ubuntu 24.04、2026-09-29）。
- AI チャット: 仮想画面の基板エディタで、依頼 → 承認 → 変更 → 前後の DRC の比較まで通した。承認しなかったときは実行されず、エラーの回は取り消され、「元に戻す」で戻り、閉じると仲介役も終わる。
  初めての人の流れ（API サーバーを有効にする → 準備（裏で走り、出力を枠に流す）→ API キーの入力 → 誤ったキーなら入れ直しを求める）も仮想画面で通した。
- このフォルダのパッチを 10.0.6 に当てた結果が、作業したブランチとまったく同じ中身になる。
