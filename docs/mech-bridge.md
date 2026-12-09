# 機構との受け渡し（kicad-plus mech）

基板と箱（FreeCAD など）のあいだで、外形・取付穴・背の高い部品・コネクタの位置を
1 つの JSON で受け渡す。手で `pcb_positions.json` のような物を作らなくてよいようにするのが目的。

```sh
# 基板 → 機構: 外形・穴・背の高い部品・コネクタを JSON に。--step で同じ原点の STEP も
kicad-plus mech export board.kicad_pcb --step --placeholder-boxes
#   → board.mech.json と board.step

# 機構 → 基板: 箱の側で決めた外形と穴の位置・径から、基板の外形と取付穴を作る
kicad-plus mech import holes.json -o board.kicad_pcb          # 新しい基板
kicad-plus mech import holes.json --board board.kicad_pcb     # 今の基板に（上書き。前の版は .kicad-plus/backup/）
```

形の機械向けの定義（JSON Schema）は [mech-bridge.schema.json](mech-bridge.schema.json)。
`mech import` が読むのは、この形のうち `units`・`origin`・`outline`・`holes` だけ
（`mech export` の出力をそのまま `mech import` に渡すこともできる）。

## 座標の決まり

- 単位は mm。**y は上向き**（機構の CAD と同じ。KiCad の画面の y 下向きとは逆）。
- 原点（`origin`）:
  - `kind: "aux"` … 基板の補助原点（ドリル・配置の原点）。`mech import` は作った基板に補助原点を置くので、
    書き出すと同じ座標に戻る。
  - `kind: "bbox"` … 外形の左下（補助原点が無い基板の既定）。
  - `origin.kicad` は、その原点の KiCad の座標（mm、y 下向き）。機構の (x, y) は KiCad の
    `(origin.kicad[0] + x, origin.kicad[1] - y)`。
- z は基板の裏面が 0、表面が `board.thickness`。表の部品は `[thickness, thickness + height]`、
  裏の部品は `[-height, 0]`。
- `--step` の STEP も同じ原点（`kicad-cli pcb export step --user-origin`）。基板の本体は z = 0 から上。

## mech export の出力

```json
{
 "schema": "kicad-plus/mech-bridge/1",
 "units": "mm",
 "source": "board.kicad_pcb",
 "origin": {"kind": "bbox", "kicad": [100.0, 150.0]},
 "board": {"thickness": 1.6, "bbox": [0.0, 0.0, 80.0, 50.0]},
 "outline": {
  "polygons": [{"outer": [[0.0, 3.0], [0.0, 47.0], "..."], "holes": []}],
  "edges": [
   {"type": "line", "start": [0.0, 3.0], "end": [0.0, 47.0]},
   {"type": "arc", "start": [0.0, 47.0], "mid": [0.8787, 49.1213], "end": [3.0, 50.0]},
   {"type": "circle", "center": [40.0, 25.0], "radius": 5.0}
  ]
 },
 "holes": [
  {"ref": "H1", "pad": "", "x": 4.0, "y": 4.0, "diameter": 3.2, "plated": false, "kind": "mounting"},
  {"ref": "H3", "pad": "1", "x": 76.0, "y": 46.0, "diameter": 3.2, "plated": true, "kind": "mounting", "pad_diameter": 6.0}
 ],
 "tall_components": [
  {"ref": "C1", "value": "470uF", "footprint": "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm", "side": "top",
   "rotation": 0.0, "x": 30.0, "y": 20.0, "bbox": [24.8, 14.8, 35.2, 25.2],
   "height": 16.5, "height_source": "3D model CP_Radial_D10.0mm_P5.00mm.step", "z": [1.6, 18.1]}
 ],
 "min_height": 3.0,
 "connectors": [
  {"ref": "J1", "value": "USB_C", "footprint": "...", "side": "top", "rotation": 90.0,
   "x": 0.5, "y": 25.0, "bbox": [-1.2, 20.5, 7.3, 29.5], "height": 3.3, "height_source": "...", "z": [1.6, 4.9]}
 ],
 "unknown_height": ["U3"],
 "step": {"file": "board.step", "origin": "same", "z0": "board bottom"}
}
```

| 項目 | 中身 |
|---|---|
| `schema` | 形の版。変わるときは末尾の数を上げる |
| `origin` | 上の「座標の決まり」 |
| `board.thickness` | 基板の厚さ（設計の設定。mm） |
| `board.bbox` | 外形の箱 `[x0, y0, x1, y1]` |
| `outline.polygons` | 外形を多角形にしたもの（円弧は細かい線分）。`outer` は外周、`holes` は外形の中の切り抜き。いちばん簡単に読める形 |
| `outline.edges` | Edge.Cuts の線そのもの（`line`・`arc`（始点・途中・終点）・`circle`・`rect`。ほかの形は `other`）。円弧を円弧のまま作り直すとき用 |
| `holes[]` | 穴。`x`・`y`・`diameter`（径。長穴は短いほう）・`plated`（めっき）。`kind` は `mounting`（取付穴の部品。ライブラリ MountingHole か部品番号 H・MH）、`npth`（部品のめっき無しの穴。コネクタの位置決めの穴は除く）、`edge_cuts`（外形の線で描いた丸）、`pin`（`--all-holes` のときの部品の足）。長穴は `slot: [幅, 高さ]`、めっきは `pad_diameter`（ランドの径） |
| `tall_components[]` | 高さが `min_height`（`--min-height`、既定 3 mm）以上の部品（コネクタは `connectors` に入れる）。`bbox` はクーテッドと 3D モデルの外形を合わせた箱、`height` は基板の面からの高さ |
| `connectors[]` | コネクタ（部品番号 J・P・CN・CON・X か、フットプリントに Connector を含む）。形は `tall_components` と同じ。`x`・`y` は部品の原点、`rotation` は KiCad の角度（反時計回り、度） |
| `unknown_height` | 高さの分からない部品（3D モデルも欄 Height も無い）。3D モデルは `kicad-plus models` と `3dmodels.toml` で |
| `step` | `--step` のとき、STEP のファイル（JSON からの相対） |

高さの出どころ（`height_source`）は、部品の欄 `Height`（mm）→ 3D モデル（STEP。`3dmodels.toml` の割り当てを先に）の順。
3D モデルの高さは STEP の点の範囲から出すので、曲面の制御点の分だけ少し大きめになることがある。

## mech import が読む形

`outline` は `mech export` と同じ `polygons` か、長方形の簡単な形のどちらか。`holes` は `x`・`y`・`diameter` が要る。

```json
{
 "units": "mm",
 "origin": {"kicad": [100.0, 150.0]},
 "outline": {"rect": {"x": 0, "y": 0, "width": 80, "height": 50, "corner_radius": 3}},
 "holes": [
  {"x": 4, "y": 4, "diameter": 3.2},
  {"x": 76, "y": 46, "diameter": 3.2, "plated": true, "pad_diameter": 6, "ref": "H3"}
 ]
}
```

- `origin` は省いてよい。省くと、基板の補助原点 → 今の外形の左下 → 新しい外形の左下がページの (100, 100) 付近、の順に決める。
  決めた原点は基板の補助原点に置く（次の `mech export` が同じ座標で書き出す）。
- 穴は取付穴の部品（`kicad-plus:MountingHole_<径>mm`、めっきは `_Pad`）として置く。部品番号は `ref` か H1・H2…。
  部品表・実装位置のファイルからは外す設定にする。同じ位置（0.01 mm 以内）に穴があれば足さない。
- `outline` があると今の外形を消して置き換える（`--keep-outline` で残す。穴だけ足すときは `outline` を書かない）。
