[English](README.md) | [日本語](README.ja.md) | **简体中文**

> 本文译自 [README.ja.md](README.ja.md)（日文版为原文），对应提交 `fab6b11`。

# kicad-plus — 无需图形界面也能处理电路板的 KiCad 改进版

（原名 **kicad-ja-plus**。旧命令名 `kicad-local`、`kicad-ja`、`pcbnew-ja`、`eeschema-ja` 仍可使用。）

在 KiCad 的基础上增加了下列内容。共有两个版本。

| 版本 | 适合的用法 |
|---|---|
| **10.0.6**（推荐） | 基于最新的稳定版。还从上游的 MR 中引入了生产数据和 DRC 相关缺陷的修复。**在没有显示器的服务器、CI 以及 AI 中都能直接运行** |
| 8.0.9 | 希望修改后的文件继续在 KiCad 8 中使用时 |

增加的内容：

- 无需打开图形界面即可处理电路板和原理图的工具（布线、移动元件、DRC/ERC、3D 图像、生产数据比较、电路仿真）
- 来自 KiCad 9～11 以及上游 MR 的功能和修复

**保存格式与对应版本的上游 KiCad 相同**，因此修改后的文件可以直接用普通的 KiCad（10 或 8）打开。
但写出的格式总是该构建所基于的版本：用 10.0.6 版重写 KiCad 8 的文件会变成 KiCad 10 格式，KiCad 8 将无法打开（要保持 KiCad 8 格式请用 8.0.9 版；`pcb update-from-schematic` 在写入旧格式的电路板之前会停止，若环境变量 `KICAD_PLUS_BUILD_8` 指向 8.0.9 版的 `build` 文件夹则用它写入）。

## 下载

**最新版：[Releases 的 Latest](https://github.com/monyuonyu/kicad-plus/releases/latest)**（推荐的 10.0.6 版；保持 KiCad 8 格式的 8.0.9 版以及以前的版本见 [Releases](https://github.com/monyuonyu/kicad-plus/releases) 列表）。
提供 Windows 安装程序和 zip，以及 Linux（Ubuntu 24.04）的 tar.gz；安装方法见下文“安装”。

## 功能

入口只有一个：`kicad-plus`（`kicad-plus help` 会列出命令）。

```
kicad-plus drc 基板.kicad_pcb            # DRC 要点（按类型的数量和位置）
kicad-plus erc 回路図.kicad_sch
kicad-plus lint 回路図.kicad_sch          # 偏离设计惯例之处（外部线路的保护、基极电阻、电源电容……）
kicad-plus render 基板.kicad_pcb iso      # 无图形界面生成 3D 图像
kicad-plus render 基板.kicad_pcb top,bottom,iso-hq   # 用逗号列出多个视角，一次生成（<板名>_<视角>.png，显示每个视角的耗时）
kicad-plus step 基板.kicad_pcb --placeholder-boxes   # STEP；列出没有 3D 模型的元件，并用外形方块代替（高度取自 Height 字段）
kicad-plus stats 基板.kicad_pcb           # 元件数、孔径等
kicad-plus netlist 回路図.kicad_sch --json   # 以 JSON 输出网表（元件、字段、引脚编号/名称/类型、网络及其节点）；电路板则取自焊盘的网络
kicad-plus drc 基板.kicad_pcb --strict    # 另外检查 DRC 即使“0 违规”也会漏掉的 3 项（无网络的焊盘、比网络类更细的走线、过期的铺铜）
kicad-plus why 基板.kicad_pcb             # 对每一对未布线连接，按层说明“为什么布不通”（禁布区、其他网络的铜、板框）
kicad-plus view 基板.kicad_pcb --drc --net GND   # 生成带注释的 2D 图（高亮网络、为 DRC 违规编号）
kicad-plus autoroute 入力.kicad_pcb 出力.kicad_pcb   # 用 Freerouting 对整板自动布线，并重新填充铺铜、运行 DRC
kicad-plus finish outline|zone|stitch|islands|widen 入力 出力 ...   # 板框、铺铜、缝合过孔、去除孤岛、按电流加宽走线

# 移动元件并布线（步骤也可从标准输入给出）
kicad-plus route 基板.kicad_pcb 出力.kicad_pcb - --instructions 手順.md <<'EOF'
findspace R10 0.25                  # 可放置位置的候选
drag R10 1,0                        # 移动后，相连的走线会绕行重布，丝印文字也会避让
autoroute R10.2 C5.1                # 自动寻找最多 1 个过孔的路径
check                               # 当场运行 DRC
EOF

kicad-plus new 试作/闪烁 --width 60 --height 45      # 新建设计（项目、原理图、带外形的电路板）
kicad-plus sch 回路図.kicad_sch 手順               # 无图形界面修改原理图（保存后检查连接和 BOM 的差异、ERC）
kicad-plus pcbsync 回路図 基板 出力                # 将原理图的修改同步到电路板
kicad-plus pcb update-from-schematic --dry-run --json 基板.kicad_pcb   # 同上，kicad-cli 风格；--dry-run 只报告变化，实际写入后再做 DRC 一致性检查
kicad-plus fab 基板.kicad_pcb -o 入稿.zip       # 下单前检查后生成投板用 zip 文件（退出码 0/1：已生成 zip，3：因检查未生成，4：失败）
kicad-plus fabdiff 前.kicad_pcb 後.kicad_pcb 比較/  # 逐层比较生产数据，输出差异图像和位置列表
kicad-plus sim run 手順.toml --out 結果/            # 从原理图自动生成 SPICE 并仿真（ngspice）
kicad-plus review 新しい版 前の版 --out 確認/        # 一次完成 ERC、DRC、3D、差异和仿真 → 報告.md（报告）
```

加上 `--instructions` 后，还会输出一份操作说明，让人可以在 KiCad 图形界面中重现相同的操作。
**从 AI 或脚本中使用**：drc、erc、why、view、stats、autoroute、finish 可用 `--json` 输出机器可读的结果；drc、erc、why 在有需要确认的问题时
返回退出码 1（无需解析文字，就能根据结果决定下一步）。10.0.6 版在没有显示器（DISPLAY）时也能运行。
详细用法见 [docs/guide.md](docs/guide.md)，工具见 [tools/README.md](tools/README.md)，电路仿真见 [tools/ksim/README.md](tools/ksim/README.md)。

## 其他程序所做的修改，在文件打开时即可看到（10.0.6 版）

当脚本、kicad-plus 工具或 AI 改写编辑器中已打开的电路板或原理图文件时，修改会立即显示在画面上。
移动的元件滑到新位置，新增的对象会发光，删除的对象会淡出。无需任何设置。

- 对电路板的修改，用一次“撤销”即可还原。视图位置和缩放保持不变。
- 如果有尚未保存的修改，则不会载入任何内容；可在上方的提示栏中选择放弃自己的修改并载入文件。
- 如果保存会覆盖其他程序的修改，会先进行确认。

## PCB 编辑器中的 AI 聊天（10.0.6 版）

电路板下方始终有一行“AI に頼む”（向 AI 提出请求）。可以针对当前打开的电路板请它查询或修改。点击右端的“別の窓に出す”，对话会变成独立窗口（会记住位置和大小）；点击窗口中的“図面の下に戻す”即可放回。
输入后按 Enter，或按上方工具栏中的 AI 按钮（星形），对话就会在这一行上方展开，按 Esc 收起。回答会边写边显示，表格和代码也会正常排版。
不需要时可以从“…”中隐藏（视图（“表示”）→ 面板（“パネル”）可再次显示）。8.0.9 版通过 视图 → 面板 → AI Chat 在右侧打开面板。

![在电路板下方向 AI 提出请求](docs/images/ai-bar.png)

- AI 会读取并修改当前打开的电路板（10.0.6 通过 KiCad 的 IPC API，8.0.9 通过 KiCad 内置的 Python）。**默认情况下，每次运行会修改电路板的代码之前，都会先展示内容并请你确认**。
  勾选“…”中的“AI のコードをたずねずに実行する”（不经询问直接运行 AI 的代码）即可跳过确认（勾选时会显示警告。该设置不会保存，关闭 KiCad 后会恢复为每次确认。运行过的代码会保留在聊天中）。
  已运行的修改可以通过一次撤销（“元に戻す”）恢复，出错那一次的修改会被回滚。
- DRC 和图像是先保存电路板的副本，再交给 kicad-cli 处理（不会改动当前打开的电路板及其文件）。
- 使用的是**你自己的 Anthropic API 密钥**。首次使用时会询问，并保存在操作系统的密钥存储中（如 Windows 的凭据管理器）。
- **Windows 版和 Linux 版（tar.gz）已附带 AI 所需的 Python 和 Claude Agent SDK**（`<KiCad>/ai-runtime`，Linux 版为 `build/ai-runtime`）。无需准备，也无需下载
  （与 AI 的对话本身需要联网）。
- 从源码构建时，首次打开会询问是否创建专用的 Python 环境（需要 Python 3.10 或更高版本以及网络连接）。
  如需手动准备：`python3 <KiCad の scripting>/kicad_ai/setup_ai.py`（`<KiCad の scripting>` 指 KiCad 的 scripting 目录）。
- 如果 KiCad 的 API 服务器未启动，会询问是否启用（与 偏好设置（“設定”）→ 插件（“プラグイン”）中的设置相同）。

## 原理图编辑器中的 AI 聊天（10.0.6 版）

原理图下方也有同样的一行。可以这样请求：“指出这张原理图中值得注意的地方”“U3 周围如果缺少电容就补上”。用法、API 密钥和隐藏方法与 PCB 编辑器相同。

![以独立窗口显示的 AI，将被修改的元件会高亮显示](docs/images/ai-schematic.png)

- AI 根据选中的元件、元件列表、连接关系、ERC 和图面图像来回答，看到的是**当前打开的内容，包括尚未保存的修改**。
- 修改先在副本上试做。**会展示“要做的事、连接的变化、ERC 的前后对比”，只有在你批准后**才写入打开的原理图。
  与其他导线或元件重叠的摆放，会在展示之前退回给 AI。等待批准期间原理图若有变化，也不会写入。
- 写入的修改只需撤销一次即可全部还原。不会替你保存。
- 可以添加、删除、移动、替换元件，修改值和字段，用标签和电源符号连接，修改注释和标题栏（仅限当前打开的图纸），也可以修改下层图纸（每次修改一张图纸）。
  被移动的元件与其他元件之间的导线会改用标签连接；不能按指定形状重新画线。

工作原理（两个编辑器相同）：面板（`common/widgets/panel_ai_chat.cpp`）只负责显示对话和处理批准，与 AI 的通信由另一个进程中的中介
（`scripting/kicad_ai/bridge.py`）完成。原理图的工具共 5 个：`get_schematic`、`find_symbol`、`change`（需批准）、`check`（ERC）、`render`，修改与 `kicad-plus sch` 使用同一套代码。电路板的工具共 4 个：`get_board`（概要和选中内容）、`run_python`（kipy 代码，需批准）、`check`（DRC）、`render`（图像）。

## 引入的修改

每个版本都记录了来源（上游的提交或 MR）、为该版本所做的调整以及验证过的内容。

- [10.0.6](patches/10.0.6/README.md)：本仓库的改进（无图形界面的布线命令、DRC 的 JSON 中包含位置和层、移动元件时的绕行、Gerber 比较等），以及**上游的 11 个 MR**（ODB++、IPC-2581 生产数据中的错误，原理图一致性检查对变体的支持，`--theme` 可指定文件等）
- [8.0.9](patches/8.0.9/README.md)：00～08（布线器的 19 处修复、从 KiCad 9～11 引入的功能等）

没有加入任何改变文件格式的功能。

## 安装（Linux，预编译版）

Releases 中提供了面向 Ubuntu 24.04（x86_64，WSL2 中的 Ubuntu 也可）的 tar.gz，10.0.6 和 8.0.9 两个版本都有
（`kicad-plus-<版本>-linux-x86_64.tar.gz` 和 `.sha256`）。
其中包含改进后的 kicad-cli、图形界面（`kicad`、`pcbnew`、`eeschema` 等）、kiface、pcbnew 的 Python 模块、图标、翻译（日语等）、
无界面工具，**AI 聊天所用的 Python 和 Claude Agent SDK（`build/ai-runtime`）**，以及 **Freerouting 及其专用 Java（`build/freerouting`）**。
**公共库也已打包在内**（`build/syslib`，自 10.0.6-plus.13、8.0.9-plus.10 起）：可执行文件通过 `ldd` 能追溯到的库全部打包，
包括 GTK 3、wxWidgets、OpenCASCADE、libgit2，另加按名称加载的 ngspice。
使用操作系统自带的只有 glibc 全套、C++ 运行时（libstdc++、libgcc_s）以及与显卡驱动相关的部分（libglapi、libvulkan；
GL/EGL 只打包 glvnd 的分发库，驱动本体用系统的）。`ldd` 看不到的东西（GTK 主题、图标、字体、gdk-pixbuf 图像加载模块、GSettings 架构等）也用系统的。
在未安装上游 KiCad 的 Ubuntu 24.04 上，解压后即可运行 kicad-cli、doctor、drc、stats、render、route（已在空容器中确认）。
未包含的是 Python 本身（`python3`，Ubuntu 自带）以及元件库、3D 模型。

1. （需要元件库、3D 模型和回归测试时）从 PPA 安装**同一系列**的上游 KiCad

   ```
   sudo add-apt-repository ppa:kicad/kicad-10.0-releases     # 8.0.9 则用 ppa:kicad/kicad-8.0-releases
   sudo apt install kicad python3-numpy python3-matplotlib python3-pil
   ```

2. 解压到任意位置，并把 `bin/` 加入 PATH

   ```
   sha256sum -c kicad-plus-10.0.6-linux-x86_64.tar.gz.sha256
   tar xzf kicad-plus-10.0.6-linux-x86_64.tar.gz
   export PATH="$PWD/kicad-plus-10.0.6-linux-x86_64/bin:$PATH"
   kicad-plus help
   kicad-plus-10.0.6-linux-x86_64/package/check-linux.sh   # 检查内容和运行情况（几十秒）
   kicad-plus test        # 回归测试。全部 OK 即说明安装正确
   ```

3. 图形界面用 `pcbnew-plus`（PCB 编辑器）、`eeschema-plus`（原理图编辑器）、`kicad-plus-gui`（项目管理器）启动
   （WSL2 中通过 WSLg 显示）。在 Python 中：`kicad-python -c "import pcbnew; print(pcbnew.Version())"`。

- 如果系统中从未启动过 KiCad，请先启动一次 `kicad-plus-gui` 或上游的 `kicad`，完成初始设置（库表）。
- `bin/` 中的入口会自动使用解压目录中的 `build/`。若从其他位置的 `bin/`（例如 git 克隆的本仓库）使用，
  请设置 `export KICAD_LOCAL_BUILD=<解压目录>/build`。
- `DEPENDS-apt.txt` 列出了打包的库和使用系统的库的来源（apt 软件包名）。
- `kicad-plus --version` 显示 kicad-plus 的版本以及基础 KiCad、上游 KiCad 的版本（也写在 `BUILD_INFO.txt` 中）。
- `kicad-plus test`（回归测试）在没有上游 KiCad 元件库（`/usr/share/kicad` 下的 symbols、footprints、3dmodels）时，
  会跳过需要它们的测试并说明原因（以 `--` 开头的行，不算 NG）。要全部运行，请安装同一系列的上游 KiCad。

整板自动布线（`kicad-plus autoroute`）所用的 [Freerouting](https://github.com/freerouting/freerouting) 2.4.1（GPL-3.0）
以及仅用于运行它的最小 Java（由 Temurin 25 经 jlink 生成）也已附带（`build/freerouting/`，来源与许可证见其中的 README.txt）。
没有安装 Java 的环境也能直接使用。若要使用其他 jar 或 java，请用 `--jar`、`FREEROUTING_JAR`、`FREEROUTING_JAVA` 指定。
Windows 版在 `<KiCad>\freerouting\` 中也有相同内容，可用 `<KiCad>\bin\freerouting.cmd`（开始菜单中的 Freerouting）启动。
从源码构建时，请自行准备 Java 25 或更高版本以及 Freerouting 的 jar（jar 的位置用 `--jar` 或 `FREEROUTING_JAR` 指定）。

## 构建（Linux）

1. 安装构建所需的软件包（Ubuntu/Debian。列表见 [patches/10.0.6/builddeps.txt](patches/10.0.6/builddeps.txt)）

   ```
   sudo apt install $(cat patches/10.0.6/builddeps.txt)     # 8.0.9 则使用 patches/8.0.9/notes/builddeps.txt
   ```

2. 获取 KiCad 源码并打上改进补丁（默认位置为 `~/src/kicad-<版本>`）

   ```
   ./apply.sh 10.0.6        # 或 ./apply.sh 8.0.9
   ```

3. 构建（在 Ubuntu 24.04 上验证过的设置。8.0.9 请将 10.0.6 替换为 8.0.9）

   ```
   cmake -S ~/src/kicad-10.0.6 -B ~/src/build-10.0.6 -G Ninja -DCMAKE_BUILD_TYPE=Release \
         -DKICAD_BUILD_PNS_DEBUG_TOOL=ON -DKICAD_SCRIPTING_WXPYTHON=OFF -DKICAD_BUILD_I18N=OFF
   ninja -C ~/src/build-10.0.6 -j4 kicad-cli pcbnew_kiface eeschema_kiface cvpcb_kiface kicad_route kicad_gerber \
         pcbnew/_pcbnew.so s3d_plugin_vrml s3d_plugin_oce s3d_plugin_idf
   ```

   构建 kicad_route（`qa/tools/pns/`）需要 `KICAD_BUILD_PNS_DEBUG_TOOL=ON`。
   内存 7GB 时最多可用 `-j5`，完整构建约需 20～30 分钟。不进行安装，直接从构建目录运行
   （`bin/` 中的入口会设置 `KICAD_RUN_FROM_BUILD_DIR` 等环境变量）。

4. 把 `bin/` 加入 PATH（或把 `bin/` 中的内容放到 `~/.local/bin`）

   ```
   export PATH="$PWD/bin:$PATH"
   kicad-plus help
   ```

   构建目录用 `KICAD_LOCAL_BUILD` 指定（默认为 `~/src/build-10.0.6`；8.0.9 则为 `export KICAD_LOCAL_BUILD=~/src/build-8.0.9`）。
   如果改变了源码的位置，请设置 `KICAD_LOCAL_SRC`。
   元件库（封装、符号、3D 模型）使用系统中安装的上游 KiCad（同一系列）的库（`/usr/share/kicad`）。

## 测试

```
kicad-plus test        # = test/regress.sh（几十秒）
```

使用 KiCad 8.0.9 自带的演示电路板（pic_programmer）和原理图（interf_u）运行布线步骤，将结果与基准（`test/baseline/`）比较，
并逐个检查各工具的运行情况。

## 目录

| 位置 | 内容 |
|---|---|
| `patches/10.0.6/` | 针对 KiCad 10.0.6 的改进（按编号排列的补丁；上游的 MR 带有作者姓名） |
| `patches/8.0.9/` | 针对 KiCad 8.0.9 的改进。`ALL-combined.patch` 是全部合并后的补丁，带编号的补丁是历史记录 |
| `bin/` | 入口（`kicad-plus`、`kicad-route`、`kicad-gerber`、`kicad-cli-plus`、`kicad-python`）及图形界面启动（`pcbnew-plus`、`eeschema-plus`、`kicad-plus-gui`） |
| `tools/` | Python 工具（review、lint、sch、sim、pcbsync、silkfix 等） |
| `test/` | 回归测试 |
| `package/` | 制作发行包的脚本（`linux.sh`：从构建目录生成 tar.gz；`check-linux.sh`：检查解压后的包） |
| `installer/` | Windows 安装程序（NSIS） |
| `docs/guide.md` | 指南（使用流程、从最新版本引入功能的方法、常见陷阱） |

## 许可证

kicad-plus 是个人制作的非官方版本，与 KiCad 项目无关，也未获其认可。KiCad 本体请见 [kicad.org](https://www.kicad.org/) 和[源代码](https://gitlab.com/kicad/code/kicad)。

GPL-3.0-or-later（与 KiCad 相同）。KiCad 本体由 KiCad 开发者编写，从上游引入的修改的作者记录在各个补丁中。
