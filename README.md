# MHGU 护石工作台

给《怪物猎人 XX／GU》用的简体中文护石工作台。选好目标后，电脑通过串口下发等待时间和 Continue 的 A/B 连按次数，ESP32 作为蓝牙手柄，在 Switch 2 上执行一轮读档、炼金、鹿角任务和护石鉴定。记录实际护石后，工作台可以反查乱数帧，并用历史结果推算下一轮参数。

**第一次使用请先看[游戏内准备与自动炼金图文指南](docs/gameplay-guide.md)**：在可可特村保存，把 **3 个精灵鹿角放进随身道具袋第一页第一格**，确认能接村★1「森林里的精灵鹿」。

[查看更新记录](CHANGELOG.md)

## 准备

- **Switch 2 与游戏存档**：当前路线按单用户、可可特村的读档位置和固定菜单编排。除了任务用的精灵鹿角，也要解锁「不可思议炼金」并备好三颗可消耗的护石和足够的龙历院点数。
- **ESP32-S3-N16R8**：用数据线把板子标有 **COM** 或 **UART** 的接口接到电脑，原生 USB 口可留空。
- **Windows 或 macOS 电脑**：工作台在电脑本地运行，不需要采集卡或浏览器串口权限。

## 安装说明

[下载完整源码 ZIP](https://github.com/fengren/MHGU/archive/refs/heads/main.zip)，解压到可写目录。首次使用需要在电脑上启动工作台，并给 ESP32 刷入固件。**已刷好工作台固件的板子换电脑时，只需启动工作台。** `mhgu-workbench-windows.zip` 是独立的工作台运行包；固件包单独下载。

### 启动工作台

工作台服务需要 [Python 3.11 或更新版本](https://www.python.org/downloads/)。启动后用浏览器访问 <http://127.0.0.1:8765>。使用时保留终端窗口，结束时按 **Ctrl+C**。

**Windows**：安装 Python 时可勾选「Add Python to PATH」。在解压目录双击 `start-windows.cmd`，首次运行会创建虚拟环境并联网安装 pyserial，随后自动打开工作台。也可以在 PowerShell 中手动安装和启动：

~~~powershell
py -3 -m venv .venv-win
.\.venv-win\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-win\Scripts\python.exe -m pc.charm_web --open-browser
~~~

**macOS**：在终端进入解压后的源码目录，先用 `python3 --version` 确认版本至少为 3.11，再运行：

~~~sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pc.charm_web --open-browser
~~~

Windows 的串口选择、检测和重试已通过模拟 COM 端口验证，尚未在 Windows 实机上验证。更多见 [Windows 使用说明](docs/windows-workbench.md)。

### 烧录预编译固件（推荐）

适用于 **ESP32-S3-N16R8** 空板或本项目固件升级。刷预编译固件只需要 Python 和乐鑫的串口烧录工具 esptool，无需安装 ESP-IDF 或 Arduino IDE。

1. [下载 ESP32-S3 固件包](https://raw.githubusercontent.com/fengren/MHGU/main/firmware/prebuilt/mhgu-esp32s3.zip)并完整解压。
2. 用数据线接开发板的 **COM／UART** 口，关闭工作台和其他占用串口的程序。在 Windows 的「设备管理器 → 端口（COM 和 LPT）」查看端口号。
3. 在解压目录打开 PowerShell，确认当前目录能看到 `flash_args`，把 `COM5` 换成实际端口：

   ~~~powershell
   py -3 -m pip install esptool==5.7.0
   py -3 -m esptool --chip esp32s3 --port COM5 write-flash "@flash_args"
   ~~~

   macOS 在同一目录运行相同命令，将 `py -3` 改为 `python3`（或已安装 esptool 的虚拟环境 Python），把 `COM5` 改为实际的 `/dev/cu.*` 设备名。

写入完成后启动工作台，按[配对和检测](#配对和检测)操作。此命令只写入固件所需的三个区域；从本项目同分区布局的固件升级时，会保留板上的蓝牙配对区。若卡在 `Connecting…`，按住 **BOOT**，轻按 **RST／EN**，松开 **BOOT**，再执行烧录命令。[固件版本及校验说明](https://github.com/fengren/MHGU/tree/main/firmware/prebuilt)。

### 编译和烧录 ESP32 固件

修改固件源码或需要自己编译时，使用 **ESP-IDF 6.1.1**。ESP-IDF 是装在电脑上的乐鑫官方开发工具，用来把源码编译成 ESP32-S3 能运行的固件。

1. 按 [ESP-IDF 6.1.1 官方安装说明](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32s3/get-started/index.html)，用 ESP-IDF 安装管理器（EIM）安装工具链。打开已激活 ESP-IDF 的终端，运行 `idf.py --version` 确认版本为 6.1.1。
2. 将数据线接到开发板的 **COM／UART** 口。Windows 在「设备管理器 → 端口（COM 和 LPT）」查看插上板子后新增的端口；macOS 可用 `ls /dev/cu.*` 对比插拔前后的设备名。烧录前关闭工作台和串口监视器等可能占用串口的程序。
3. 在**完整源码的根目录**执行以下命令。把 `COM5` 换成实际端口；macOS 使用实际的 `/dev/cu.*` 设备名，例如 `/dev/cu.usbserial-0001`。

   ~~~sh
   idf.py -C firmware -B build -D IDF_TARGET=esp32s3 -D MHGU_BASELINE=OFF build
   idf.py -C firmware -B build -p COM5 flash
   ~~~

如果烧录一直停在 `Connecting…`，按住板上的 **BOOT**，轻按 **RST／EN**，松开 **BOOT**，再执行烧录命令。通常不需要先擦除闪存。更多见[固件烧录与分段调试](docs/mhxx-route.md#烧录固件)。

### 配对和检测

ESP32 保持连接电脑，启动工作台。在 Switch 2 打开「手柄 → 更改握法/顺序」，等待 ESP32 完成配对。随后在工作台选择实际串口，点「检测」，看到「手柄已就绪」即可开始。

如果串口没有出现在下拉框，确认数据线支持传数据、系统能识别串口，再用 `--serial-port` 指定它：Windows 可运行 `.\start-windows.cmd --serial-port COM5`；macOS 可运行 `.venv/bin/python -m pc.charm_web --open-browser --serial-port /dev/cu.usbserial-0001`。把示例端口换成实际设备名。

## 跑一轮自动炼金

1. 按[配对和检测](#配对和检测)确认工作台显示「手柄已就绪」，并按[游戏内准备指南](docs/gameplay-guide.md)核对存档和道具。
2. 在「选择护石」里选目标。可以从「推荐」挑一颗，也可以在「搜索」用下拉菜单选种类、技能、点数和孔位，再点「查找护石」查看候选。技能下拉支持输入关键词筛选；选「无第二技能」只查单技能。点候选旁的 ☆ 可存到当前浏览器的「收藏」。
3. 核对「目标参数」。首轮按目标帧估算 Continue 等待、A/B 次数和读档前等待；录入实测护石并确认结果帧后，工作台自动校准下一轮。页面直接显示算出的 A/B 次数。需要手调等待时可展开「高级设置」；读档前等待可用秒或帧填写。
4. 完全关闭游戏，在 Switch 主界面选中游戏图标，点「开始自动炼金」。ESP32 会打开游戏，按参数读档，提交炼金，完成鹿角任务，再回村鉴定。路线按预设按钮操作；如果游戏实际画面不符，点「停止」并检查现场。
5. 路线在任务结算时选择「不保存」。看到鉴定结果后先录入第一颗护石。游戏仍在前台时，点「退出重试」会关闭游戏并用页面上的最新参数开始下一轮。

## 用 Agent 控制

在连接 ESP32 的电脑上，从本项目目录打开 Codex，调用 [`$mhgu-control`](.agents/skills/mhgu-control/SKILL.md)。例如说「查一下 4723 帧的护石和首轮参数」，或「可可特村存档和道具已准备好，游戏已关闭，HOME 高亮游戏图标；请开始 4723 帧一轮」。

Agent 和网页共用本机工作台，先保持工作台服务运行。也可以直接用项目 Python 在源码目录执行命令：

~~~sh
python -m pc.charm_agent plan 4723
python -m pc.charm_agent check
python -m pc.charm_agent start 4723 --confirm-screen
python -m pc.charm_agent status
python -m pc.charm_agent stop
~~~

只有确认 Switch 停在正确画面后才加 `--confirm-screen`。若列出多个串口，检测、开始和重试时加 `--serial-port COM12`（换成实际端口）。命令默认按目标帧估算；网页里的实测参数也可以用 `--timing-ms` 手动传入。完整命令见 `python -m pc.charm_agent --help`。

## 护石历史与计时

点击「录入一轮」，核对该轮实际使用的参数，再填第一颗护石的种类、技能顺序、点数和孔位。可直接填已知帧号或乱数时间（如 `1 分 11 秒 17 帧`），也可点「反查帧号」。全局反查默认搜索第 0–10,000,000 帧，可缩小到自定义范围；有多个候选时，核对后再保存。历史保存在当前浏览器，可以编辑、删除或清空。

历史的「距目标（帧）」为 **实际帧 − 目标帧**：正数表示偏晚，负数表示偏早。把一条记录设为参考会刷新下一轮的自动参数，也可恢复自动参考。工作台通常用读档前等待做细调，用 A/B 次数做粗调。手动调整后也可以点「恢复自动计算」。

- **已用时间**：从板子发出打开游戏的第一个 A 开始，到发出确认投入护石的 A 为止；退出旧游戏和后续任务不计入。
- **A/B 连按进度**：显示已开始轮数与本轮计划轮数。每轮额外推进约 700 乱数帧；完成 4 轮时，「Continue 额外推进（仅 A/B）」约为 +2,800 帧。
- **预估乱数帧**：计入已用时间（30 帧/秒）、A/B 的额外推进和正常进入 Continue 的那次 A（约 700 帧）。实际结果以护石反查为准。

## 开发与数据来源

- `firmware/`：ESP32-S3 固件，使用 [espp/switch2_pro 1.4.8](https://components.espressif.com/components/espp/switch2_pro/versions/1.4.8/readme) 处理手柄连接。参阅[烧录与分段调试](docs/mhxx-route.md)、[手柄调试与串口协议](docs/controller-development.md)。
- `pc/`：Python 串口控制、本地服务和简体中文页面。源码目录运行 `python scripts/package_windows.py` 可生成 `dist/mhgu-workbench-windows.zip`，供已刷好固件的开发板使用。
- 护石目标数据来自 [apmnnn/mhxx-rng 的护石清单](https://github.com/apmnnn/mhxx-rng/blob/main/docs/charms.md)。本地副本记录了[源表提交](pc/data/charms-revision.txt)，并保留其 [MIT 许可证](pc/data/mhxx-rng-LICENSE)。上游手柄示例的许可证保存在源码的 `firmware/UPSTREAM-LICENSE`。

安装 `requirements.txt` 后，从源码目录运行测试：

~~~sh
python -m unittest discover -s tests -p 'test_*.py'
sh tests/check-firmware-logic.sh
~~~

固件逻辑测试需要 POSIX shell 和 C++ 编译器。实机上的菜单位置、加载耗时和护石结果需要在对应存档里核对。
