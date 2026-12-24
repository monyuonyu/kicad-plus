**English** | [日本語](README.ja.md) | [简体中文](README.zh-CN.md)

> Translated from [README.ja.md](README.ja.md) (the Japanese version is the original) at commit `fab6b11`.

# kicad-plus — an enhanced KiCad that can work on boards without a GUI

(Formerly **kicad-ja-plus**. The old command names `kicad-local`, `kicad-ja`, `pcbnew-ja` and `eeschema-ja` still work.)

This is KiCad with the additions listed below. It comes in two versions.

| Version | Best for |
|---|---|
| **10.0.6** (recommended) | Based on the latest stable release. Also includes fixes for fabrication output and DRC bugs taken from upstream MRs. **Runs as-is on headless servers, in CI, and from AI agents** |
| 8.0.9 | When you want to keep using your edited files with KiCad 8 |

What was added:

- Tools for working on boards and schematics without opening the GUI (routing, moving footprints, DRC/ERC, 3D images, comparing fabrication output, circuit simulation)
- Features and fixes from KiCad 9–11 and from upstream MRs

**The file format is the same as upstream KiCad of the same version**, so files you edit open as-is in regular KiCad (10 or 8).
Files are always written in the format of the build's own KiCad version: rewriting a KiCad 8 file with the 10.0.6 build turns it into KiCad 10 format, which KiCad 8 cannot open (keep KiCad 8 files with the 8.0.9 build; `pcb update-from-schematic` stops before writing an older-format board, and writes it with the 8.0.9 build if the `KICAD_PLUS_BUILD_8` environment variable points to that build's `build` folder).

## Download

**Latest version: [Releases, Latest](https://github.com/monyuonyu/kicad-plus/releases/latest)** (the recommended 10.0.6 build; the 8.0.9 build that keeps the KiCad 8 format and earlier versions are listed on [Releases](https://github.com/monyuonyu/kicad-plus/releases)).
There are a Windows installer and zip, and a Linux (Ubuntu 24.04) tar.gz; see "Installing" below.

## What it can do

There is a single entry point, `kicad-plus` (`kicad-plus help` lists the commands).

```
kicad-plus drc 基板.kicad_pcb            # DRC summary (count and location per violation type)
kicad-plus erc 回路図.kicad_sch
kicad-plus lint 回路図.kicad_sch          # departures from common design practice (protection on external lines, base resistors, supply capacitors...)
kicad-plus render 基板.kicad_pcb iso      # 3D image without a GUI
kicad-plus render 基板.kicad_pcb top,bottom,iso-hq   # several views in one call (<board>_<view>.png, time per view)
kicad-plus step 基板.kicad_pcb --placeholder-boxes   # STEP; lists parts with no 3D model and substitutes an outline box (height from the Height field; not for mounting holes etc.)
                                                    # VRML (.wrl) models are swapped for a same-named STEP or boxed; exit 0 when written (--strict: 1 if bodies are missing)
kicad-plus models 基板.kicad_pcb --all    # 3D model per part (present / mapped / file not found / none); a 3dmodels.toml next to the board maps vendor STEP files, and render / step use them first
kicad-plus mech export 基板.kicad_pcb --step   # to the enclosure (FreeCAD etc.): outline, mounting holes, tall parts (height from the 3D models) and connectors (with an approximate mating space) as JSON, plus a STEP with the same origin (docs/mech-bridge.md)
kicad-plus mech check-models 基板.kicad_pcb   # how far each 3D model sits from its courtyard, per side (checks 3dmodels.toml offset/rotate)
kicad-plus mech import holes.json --board 基板.kicad_pcb   # from the enclosure: board outline and mounting holes from the JSON positions and diameters
kicad-plus stats 基板.kicad_pcb           # part count, hole sizes, etc.
kicad-plus netlist 回路図.kicad_sch --json   # netlist as JSON (parts, fields, pin number/name/type, nets and their nodes); for a board, from the pad nets
kicad-plus drc 基板.kicad_pcb --strict    # also the 3 things DRC misses even at "0 violations" (pads without a net, tracks thinner than the netclass, stale zone fills)
kicad-plus why 基板.kicad_pcb             # for each unrouted pair, "why it can't be routed" (keepouts, copper of other nets, board outline), per layer
kicad-plus view 基板.kicad_pcb --drc --net GND   # annotated 2D image (highlighted nets, numbered DRC violations)
kicad-plus autoroute 入力.kicad_pcb 出力.kicad_pcb   # autoroute the whole board with Freerouting, then refill zones and run DRC
kicad-plus finish outline|zone|stitch|islands|widen 入力 出力 ...   # board outline, zones, stitching vias, island removal, widening tracks from current

# Staged work can overwrite one board (omit the output; the previous version is kept in .kicad-plus/backup/, no intermediate boards in the project)
kicad-plus finish outline 基板.kicad_pcb --round 2
kicad-plus finish zone 基板.kicad_pcb --net GND
kicad-plus autoroute 基板.kicad_pcb
kicad-plus undo 基板.kicad_pcb            # one step back (kicad-plus history lists the backups)
kicad-plus clean                         # remove the work folder .kicad-plus/ (it carries its own .gitignore)
kicad-plus finish widen 入力 出力 --intent intent.json   # widen every net that has a current in intent.json
kicad-plus ingest 回路図 基板 --out 出力.kicad_pcb --intent intent.json [--place]   # bring in a board made by another tool (Zener etc.): PWR_FLAG, no-connect marks, net names matched to the schematic, netclasses, placement rules, checks (docs/ingest.md)
kicad-plus doctor                        # which commands work here (falls back to the stock KiCad when there is no build)

# Move parts and route (steps can also come from stdin)
kicad-plus route 基板.kicad_pcb 出力.kicad_pcb - --instructions 手順.md <<'EOF'
findspace R10 0.25                  # candidate places where it fits (none is a failure)
place R60 auto                      # place it at the best candidate (same rotation when the distances tie)
drag R10 1,0                        # moving it reroutes the connected tracks around it and moves silkscreen text out of the way
autoroute R10.2 C5.1                # automatically find a path with at most 1 via
check                               # DRC on the spot
EOF
# At the end it lists parts still outside the board (unplaced); any failure or unplaced part gives exit code 1
# (no routing to unplaced parts; autoroute does not start while parts are unplaced, unless --allow-unplaced)

kicad-plus new 試作/点滅 --width 60 --height 45     # start a new design: project, schematic and a board with its outline
kicad-plus sch 回路図.kicad_sch 手順               # edit a schematic without a GUI (after saving: connectivity and BOM diff, ERC)
kicad-plus sch noconnect 回路図.kicad_sch A1.1,A1.D1/TX   # no-connect markers on unused pins (by number or name, at the connection point; idempotent)
kicad-plus sch set 回路図.kicad_sch H1,H2,H3,H4 --exclude-from-bom   # symbol attributes (--exclude-from-board, --dnp; --include-in-bom etc. to undo)
kicad-plus pcbsync 回路図 基板 出力                # push schematic changes to the board
kicad-plus pcb update-from-schematic --dry-run --json 基板.kicad_pcb   # the same, kicad-cli style; --dry-run only reports changes, a real run ends with a DRC parity check
                                                  # (an older-format board is not written, exit 3: set KICAD_PLUS_BUILD_8 or pass --allow-format-upgrade)
kicad-plus fab board.kicad_pcb order.zip         # pre-order checks, then the zip file for the fab (-o order.zip also works; never any drill marks,
                                                 # whatever the plot settings; exit 0/1: zip written, 3: stopped by the checks, 4: failed)
kicad-plus fab board.kicad_pcb --assembly --jlcpcb   # also the assembly BOM and positions, and the JLCPCB-style BOM and CPL, next to the zip
kicad-plus bom export 回路図.kicad_sch     # parts list (xlsx and CSV) from the symbol fields (MPN, supplier, URL, unit price); lists missing fields (--check-urls also checks the URLs open)
kicad-plus fabdiff 前.kicad_pcb 後.kicad_pcb 比較/  # compare fabrication output layer by layer, with diff images and a list of locations
kicad-plus sim run 手順.toml --out 結果/            # build SPICE automatically from the schematic and simulate (ngspice)
kicad-plus review 新しい版 前の版 --out 確認/        # ERC, DRC, 3D, diffs and simulation in one run → 報告.md (report)
```

With `--instructions`, it also writes a step-by-step guide that lets a person reproduce the same operations in the KiCad GUI.
**Using it from AI or scripts**: drc, erc, why, view, stats, autoroute, finish and ingest output machine-readable results with `--json`, and drc, erc and why return
exit code 1 when something needs checking (so the next decision can be made from the result without parsing text).
Net names (`--net` and the like) match with or without the root-sheet `/` (`GND` finds `/GND`, and the tool says which net it used). The 10.0.6 version runs without a display (DISPLAY).
For details see [docs/guide.md](docs/guide.md), for the tools [tools/README.md](tools/README.md), and for circuit simulation [tools/ksim/README.md](tools/ksim/README.md).

## Changes by other programs show up while the file is open (10.0.6 version)

When a script, a kicad-plus tool or an AI writes to a board or schematic that is open in the editor, the change appears there at once.
Parts that moved glide to their new place, new items glow, and removed items fade. There is nothing to set up.

- A change to a board is undone with one Undo. The view stays where it is.
- If you have unsaved changes, nothing is loaded; the bar at the top offers to discard yours and load the file.
- Saving over the change of another program asks first.

## AI chat in the PCB editor (10.0.6 version)

A line to ask the AI is always there below the board. You can ask it to look things up or make changes in the open board.
Type and press Enter, or press the AI button (the star) in the top toolbar: the conversation opens above the line, and Esc folds it. The button "別の窓に出す" ("Open in its own window") at the right end moves the conversation into its own window, which remembers its place and size; "図面の下に戻す" ("Put back below the drawing") in that window returns it. The answer appears as it is written, with tables and code laid out.
If you do not want it, hide it from "…" (View ("表示") → Panels ("パネル") brings it back). In the 8.0.9 version, View → Panels → AI Chat opens a panel on the right.

![Asking the AI below the board](docs/images/ai-bar.png)

- The AI reads and edits the open board (10.0.6 uses KiCad's IPC API, 8.0.9 uses the Python inside KiCad). **By default, any code that changes the board is shown in the conversation for you to confirm every time before it runs**.
  Checking "AI のコードをたずねずに実行する" ("run AI code without asking") under "…" skips the confirmation (a warning is shown when you turn it on. It is not saved, so it goes back to asking every time after you close KiCad. The code that was run stays in the chat).
  Changes that were run can be reverted with a single Undo ("元に戻す"), and changes from a run that ended in an error are rolled back.
- DRC and images work by saving a copy of the board and running kicad-cli on it (the open board and its file are not changed).
- It uses **your own Anthropic API key**. You are asked for it the first time, and it is stored in the OS key store (Credential Manager on Windows, etc.).
- **The Windows version and the Linux tar.gz bundle the Python and Claude Agent SDK for the AI** (`<KiCad>/ai-runtime`; `build/ai-runtime` on Linux). No setup or download is needed
  (the conversation with the AI itself needs an Internet connection).
- When built from source, the first time you open it you are asked whether to create a dedicated Python environment (needs Python 3.10 or later and an Internet connection).
  To set it up by hand: `python3 <KiCad の scripting>/kicad_ai/setup_ai.py` (`<KiCad の scripting>` = KiCad's scripting directory).
- If KiCad's API server is stopped, you are asked whether to enable it (the same setting as Preferences ("設定") → Plugins ("プラグイン")).

## AI chat in the schematic editor (10.0.6 version)

The same line is below the schematic. You can ask things like "tell me what looks wrong in this schematic" or "add any missing capacitors around U3". Use, API key and hiding work as in the PCB editor.

![The AI in its own window; the parts it would change are highlighted](docs/images/ai-schematic.png)

- The AI answers from the selected parts, the part list, the connections, ERC and pictures of the drawing. It sees **what is open right now, including unsaved changes**.
- A change is first tried on a copy. **You are shown the steps, the change in connections and ERC before/after, and it goes into the open schematic only if you approve**.
  A placement that overlaps other wires or parts is sent back to the AI before you see it. If the schematic changed while waiting for you, nothing is put in.
- One undo takes the whole change back. Nothing is saved for you.
- It can add, delete, move and swap parts, edit values and fields, connect with labels and power symbols, and edit notes and the title block (of the sheet that is open), also on sub-sheets (one sheet per change).
  Wires from a moved part to other parts are replaced by labels; it cannot redraw wires in a shape you want.

How it works (both editors): the panel (`common/widgets/panel_ai_chat.cpp`) only shows the conversation and handles approvals; the exchange with the AI is done by a broker in a separate process
(`scripting/kicad_ai/bridge.py`). The schematic has 5 tools: `get_schematic`, `find_symbol`, `change` (with approval), `check` (ERC) and `render`; changes use the same code as `kicad-plus sch`. The board has 4 tools: `get_board` (overview and selection), `run_python` (kipy code, with approval), `check` (DRC) and `render` (images).

## Included changes

For each version, the change list gives the source (upstream commit or MR), the adjustments made for that version, and what was verified.

- [10.0.6](patches/10.0.6/README.md): this repository's improvements (headless routing commands, location and layer in DRC JSON, rerouting around moved parts, Gerber comparison, etc.) and **11 upstream MRs** (errors in ODB++ and IPC-2581 fabrication output, variant support in the schematic parity check, a file for `--theme`, etc.)
- [8.0.9](patches/8.0.9/README.md): 00–08 (19 router fixes, features backported from KiCad 9–11, etc.)
- [Upstream issue and MR triage](docs/issue-triage/README.md) (in Japanese): every open upstream KiCad issue and MR, with whether it is fixed here and why (fixes come with a reproduction script)

No feature that changes the file format is included.

## Installing (Linux, prebuilt)

tar.gz files for Ubuntu 24.04 (x86_64; Ubuntu on WSL2 works too) are on the Releases page for both 10.0.6 and 8.0.9
(`kicad-plus-<version>-linux-x86_64.tar.gz` and `.sha256`).
They contain the improved kicad-cli, the GUI (`kicad`, `pcbnew`, `eeschema` and others), the kifaces, the pcbnew Python module, icons,
translations (Japanese and others), the headless tools, **the Python and Claude Agent SDK for the AI chat (`build/ai-runtime`)**, and **Freerouting with its own Java runtime (`build/freerouting`)**.
**The shared libraries are bundled too** (`build/syslib`; from 10.0.6-plus.13 and 8.0.9-plus.10): every library the executables reach through `ldd`,
including GTK 3, wxWidgets, OpenCASCADE and libgit2, plus ngspice, which is loaded by name.
Only glibc, the C++ runtime (libstdc++, libgcc_s) and the parts tied to the graphics driver (libglapi, libvulkan; for GL/EGL only the glvnd
dispatch libraries are bundled, the driver itself is the OS's) come from the OS. Things `ldd` does not show (GTK themes, icons, fonts,
gdk-pixbuf image loaders, GSettings schemas) also come from the OS.
On Ubuntu 24.04 without upstream KiCad, kicad-cli, doctor, drc, stats, render and route work right after extracting (checked in an empty container).
Not included: Python itself (`python3`, present on Ubuntu from the start) and the part libraries and 3D models.

1. (For the part libraries, 3D models and the regression tests) install upstream KiCad **of the same series** from the PPA

   ```
   sudo add-apt-repository ppa:kicad/kicad-10.0-releases     # for 8.0.9: ppa:kicad/kicad-8.0-releases
   sudo apt install kicad python3-numpy python3-matplotlib python3-pil
   ```

   It works without it; then commands that look parts up in the libraries, and the parts' bodies in 3D pictures (`--placeholder-boxes` puts outline boxes instead), are not available.

2. Extract it anywhere and add `bin/` to PATH

   ```
   sha256sum -c kicad-plus-10.0.6-linux-x86_64.tar.gz.sha256
   tar xzf kicad-plus-10.0.6-linux-x86_64.tar.gz
   export PATH="$PWD/kicad-plus-10.0.6-linux-x86_64/bin:$PATH"
   kicad-plus help
   kicad-plus-10.0.6-linux-x86_64/package/check-linux.sh   # checks the contents and that things run (tens of seconds)
   kicad-plus test        # regression tests. If everything is OK, the installation is correct
   ```

3. Start the GUI with `pcbnew-plus` (PCB editor), `eeschema-plus` (schematic editor) or `kicad-plus-gui` (project manager)
   (on WSL2 it appears through WSLg). From Python: `kicad-python -c "import pcbnew; print(pcbnew.Version())"`.

- If KiCad has never been started on the system, start `kicad-plus-gui` or upstream `kicad` once to finish the first-run setup (library tables).
- The launchers in `bin/` use the `build/` inside the extracted folder automatically. To use them from another `bin/` (e.g. a git clone of this repository),
  set `export KICAD_LOCAL_BUILD=<extracted folder>/build`.
- `DEPENDS-apt.txt` lists where the bundled libraries and the libraries used from the OS came from (apt package names).
- `kicad-plus --version` prints the kicad-plus version and the versions of the base KiCad and of upstream KiCad (also in `BUILD_INFO.txt`).
  Releases: pass the tags you are going to publish to the `Build and test` workflow (input `tags`, e.g. `v10.0.6-plus.17 v8.0.9-plus.12`)
  so `VERSION` is the tag; if you forget, `publish.yml` rewrites `VERSION` to the tag when the build is from the tag's commit
  (`package/release_version.sh`) and refuses otherwise.
- `kicad-plus test` (the regression tests) skips, with the reason, the checks that need upstream KiCad's part libraries
  (symbols, footprints and 3dmodels under `/usr/share/kicad`) when they are absent (lines starting with `--`; not counted as NG).
  Install upstream KiCad of the same series to run them all.

For whole-board autorouting (`kicad-plus autoroute`), [Freerouting](https://github.com/freerouting/freerouting) 2.4.1 (GPL-3.0)
and a minimal Java runtime just for it (jlinked from Temurin 25) are bundled (`build/freerouting/`; origin and licenses in its README.txt).
It works on systems without Java. To use another jar or java, set `--jar`, `FREEROUTING_JAR` or `FREEROUTING_JAVA`.
The Windows version has the same in `<KiCad>\freerouting\`, started with `<KiCad>\bin\freerouting.cmd` (Freerouting in the Start menu).
When building from source, provide Java 25 or later and the Freerouting jar yourself (jar location with `--jar` or `FREEROUTING_JAR`).

## Building (Linux)

1. Install the build dependencies (Ubuntu/Debian. The list is in [patches/10.0.6/builddeps.txt](patches/10.0.6/builddeps.txt))

   ```
   sudo apt install $(cat patches/10.0.6/builddeps.txt)     # for 8.0.9: patches/8.0.9/notes/builddeps.txt
   ```

2. Fetch the KiCad source and apply the changes (default location is `~/src/kicad-<version>`)

   ```
   ./apply.sh 10.0.6        # or ./apply.sh 8.0.9
   ```

3. Build (settings verified on Ubuntu 24.04. For 8.0.9, replace 10.0.6 with 8.0.9)

   ```
   cmake -S ~/src/kicad-10.0.6 -B ~/src/build-10.0.6 -G Ninja -DCMAKE_BUILD_TYPE=Release \
         -DKICAD_BUILD_PNS_DEBUG_TOOL=ON -DKICAD_SCRIPTING_WXPYTHON=OFF -DKICAD_BUILD_I18N=OFF
   ninja -C ~/src/build-10.0.6 -j4 kicad-cli pcbnew_kiface eeschema_kiface cvpcb_kiface kicad_route kicad_gerber \
         pcbnew/_pcbnew.so s3d_plugin_vrml s3d_plugin_oce s3d_plugin_idf
   ```

   `KICAD_BUILD_PNS_DEBUG_TOOL=ON` is needed to build kicad_route (`qa/tools/pns/`).
   With 7 GB of memory, up to `-j5` works, and a full build takes about 20–30 minutes. Nothing is installed; it runs from the build directory
   (the entry points in `bin/` set `KICAD_RUN_FROM_BUILD_DIR` and so on).

4. Add `bin/` to PATH (or put the contents of `bin/` in `~/.local/bin`)

   ```
   export PATH="$PWD/bin:$PATH"
   kicad-plus help
   ```

   Set the build directory with `KICAD_LOCAL_BUILD` (default `~/src/build-10.0.6`; for 8.0.9, `export KICAD_LOCAL_BUILD=~/src/build-8.0.9`).
   If you moved the source, set `KICAD_LOCAL_SRC`.
   The part libraries (footprints, symbols, 3D models) come from the upstream KiCad (same series) installed on the system (`/usr/share/kicad`).

## Tests

```
kicad-plus test        # = test/regress.sh (a few tens of seconds)
```

Using the demo board (pic_programmer) and schematic (interf_u) that ship with KiCad 8.0.9, it runs routing steps and compares the results with the baseline (`test/baseline/`),
and also checks each tool individually.

## Folders

| Location | Contents |
|---|---|
| `patches/10.0.6/` | Changes for KiCad 10.0.6 (numbered patches; upstream MRs carry the author's name) |
| `patches/8.0.9/` | Changes for KiCad 8.0.9. `ALL-combined.patch` combines them all; the numbered patches are a historical record |
| `bin/` | Entry points (`kicad-plus`, `kicad-route`, `kicad-gerber`, `kicad-cli-plus`, `kicad-python`) and GUI launchers (`pcbnew-plus`, `eeschema-plus`, `kicad-plus-gui`) |
| `tools/` | Python tools (review, lint, sch, sim, pcbsync, silkfix, ingest, etc.) |
| `adapters/` | Bridges from other board generators to `kicad-plus ingest` (`zener.py`: Zener .zen) |
| `test/` | Regression tests |
| `package/` | Scripts that build the distribution (`linux.sh`: makes a tar.gz from the build directory; `check-linux.sh`: checks an extracted package) |
| `installer/` | Windows installer (NSIS) |
| `docs/guide.md` | Guide (workflow, how to bring in features from the latest version, pitfalls) |

## License

kicad-plus is an unofficial build by an individual and is not affiliated with or endorsed by the KiCad project. For KiCad itself see [kicad.org](https://www.kicad.org/) and [its source](https://gitlab.com/kicad/code/kicad).

GPL-3.0-or-later (same as KiCad). KiCad itself is by the KiCad developers, and the authors of changes taken from upstream are recorded in each patch.
