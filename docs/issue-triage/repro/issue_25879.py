#!/usr/bin/env python3
# Issue 25879: PAD::operator= and PCB_VIA::operator= do not copy m_zoneLayerOverrides (the zone
# fill result "zone copper touches this pad/via on layer X"). Copies (undo images) and
# BOARD_ITEM::SwapItemData (undo/redo, std::swap) lose it.
# usage: <kicad python> issue_25879.py     (run with the pcbnew Python module of the build to test)
import sys
import pcbnew

board = pcbnew.BOARD()
fp = pcbnew.FOOTPRINT(board)
board.Add(fp)
pad = pcbnew.PAD(fp)
fp.Add(pad)
via = pcbnew.PCB_VIA(board)
board.Add(via)

bad = []
for name, item, cls in (("pad", pad, pcbnew.PAD), ("via", via, pcbnew.PCB_VIA)):
    item.SetZoneLayerOverride(pcbnew.F_Cu, pcbnew.ZLO_FORCE_FLASHED)

    # The image an undo keeps is a copy of the item
    image = cls(item)
    copied = image.GetZoneLayerOverride(pcbnew.F_Cu)

    # Undo swaps the item with its image
    item.SetZoneLayerOverride(pcbnew.F_Cu, pcbnew.ZLO_NONE)
    image.SetZoneLayerOverride(pcbnew.F_Cu, pcbnew.ZLO_FORCE_FLASHED)
    item.SwapItemData(image)
    swapped = item.GetZoneLayerOverride(pcbnew.F_Cu)

    print(f"{name}: copy keeps FORCE_FLASHED: {copied == pcbnew.ZLO_FORCE_FLASHED}, "
          f"swap restores FORCE_FLASHED: {swapped == pcbnew.ZLO_FORCE_FLASHED}")
    if copied != pcbnew.ZLO_FORCE_FLASHED or swapped != pcbnew.ZLO_FORCE_FLASHED:
        bad.append(name)

if bad:
    print("REPRODUCED: the zone layer override is lost for", ", ".join(bad))
else:
    print("NOT_REPRODUCED")
