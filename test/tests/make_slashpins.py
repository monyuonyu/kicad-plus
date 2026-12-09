#!/usr/bin/env python3
"""試験用の回路図: 端子名に「/」がある部品（D1/TX など）を未接続のまま置いた回路図。GND は 2 本（3・5 番、
ラベルでつながる）、取付穴 H1〜H4（記号は部品表に入れる。フットプリントは部品表から除く）。
schematic-parity の net_conflict（{slash} の扱い）と sch noconnect・sch set の試験に使う。
  python3 make_slashpins.py <出力フォルダ>   → slash.kicad_sch（と .kicad_pro）
"""
import sys, uuid
from pathlib import Path

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
u = lambda: str(uuid.uuid4())
PINS = [("1", "D1/TX", 3.81), ("2", "D0/RX", 1.27), ("3", "GND", -1.27), ("4", "VUSB/5V", -3.81), ("5", "GND", -6.35)]
pins = "\n".join(
    f'''      (pin bidirectional line (at -5.08 {y} 0) (length 2.54)
        (name "{n}" (effects (font (size 1.27 1.27))))
        (number "{num}" (effects (font (size 1.27 1.27)))))''' for num, n, y in PINS)
hole = '''    (symbol "test:MountingHole"
      (exclude_from_sim no) (in_bom yes) (on_board yes)
      (property "Reference" "H" (at 0 2.54 0) (effects (font (size 1.27 1.27))))
      (property "Value" "MountingHole" (at 0 -2.54 0) (effects (font (size 1.27 1.27))))
      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (property "Description" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (symbol "MountingHole_0_1" (circle (center 0 0) (radius 1.27) (stroke (width 0.254) (type default)) (fill (type none))))
    )'''
def inst(lib, ref, val, fp, x, y, npins):
    pl = "\n".join(f'    (pin "{i}" (uuid "{u()}"))' for i in range(1, npins + 1))
    return f'''  (symbol (lib_id "{lib}") (at {x} {y} 0) (unit 1)
    (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)
    (uuid "{u()}")
    (property "Reference" "{ref}" (at {x} {y - 7.62} 0) (effects (font (size 1.27 1.27))))
    (property "Value" "{val}" (at {x} {y + 7.62} 0) (effects (font (size 1.27 1.27))))
    (property "Footprint" "{fp}" (at {x} {y} 0) (effects (font (size 1.27 1.27)) (hide yes)))
    (property "Datasheet" "" (at {x} {y} 0) (effects (font (size 1.27 1.27)) (hide yes)))
    (property "Description" "" (at {x} {y} 0) (effects (font (size 1.27 1.27)) (hide yes)))
{pl}
    (instances (project "slash" (path "/{root}" (reference "{ref}") (unit 1))))
  )'''
root = u()
syms = [inst("test:Nano4", "A1", "Nano4", "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical", 101.6, 101.6, 5)]
for i, (x, y) in enumerate([(140, 90), (150, 90), (140, 110), (150, 110)], 1):
    syms.append(inst("test:MountingHole", f"H{i}", "MountingHole", "MountingHole:MountingHole_3.2mm_M3", x, y, 0))
sch = f'''(kicad_sch
  (version 20250114)
  (generator "eeschema")
  (generator_version "9.0")
  (uuid "{root}")
  (paper "A4")
  (lib_symbols
    (symbol "test:Nano4"
      (exclude_from_sim no) (in_bom yes) (on_board yes)
      (property "Reference" "A" (at 0 6.35 0) (effects (font (size 1.27 1.27))))
      (property "Value" "Nano4" (at 0 -6.35 0) (effects (font (size 1.27 1.27))))
      (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (property "Description" "" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
      (symbol "Nano4_0_1" (rectangle (start -2.54 5.08) (end 2.54 -7.62) (stroke (width 0.254) (type default)) (fill (type background))))
      (symbol "Nano4_1_1"
{pins}
      )
    )
{hole}
  )
  (global_label "GND" (shape input) (at 96.52 102.87 180) (fields_autoplaced yes)
    (effects (font (size 1.27 1.27)) (justify right))
    (uuid "{u()}")
  )
  (global_label "GND" (shape input) (at 96.52 107.95 180) (fields_autoplaced yes)
    (effects (font (size 1.27 1.27)) (justify right))
    (uuid "{u()}")
  )
{chr(10).join(syms)}
  (sheet_instances (path "/" (page "1")))
)
'''
(out / "slash.kicad_sch").write_text(sch)
(out / "slash.kicad_pro").write_text('{"meta": {"filename": "slash.kicad_pro", "version": 3}}\n')
print(out / "slash.kicad_sch")
