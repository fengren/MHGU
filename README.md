# MHGU 护石工作台

给《怪物猎人 XX／GU》用的简体中文护石工作台。选好目标后，电脑通过串口下发等待时间和 Continue 的 A/B 连按次数，ESP32 作为蓝牙手柄，在 Switch 2 上执行一轮读档、炼金、鹿角任务和护石鉴定。记录实际护石后，工作台可以反查乱数帧，并用历史结果推算下一轮参数。

**第一次使用请先看[游戏内准备与自动炼金图文指南](docs/gameplay-guide.md)**：在可可特村保存，把 **3 个精灵鹿角放进随身道具袋第一页第一格**，确认能接村★1「森林里的精灵鹿」。

## 准备

- **Switch 2 与游戏存档**：当前路线按单用户、可可特村的读档位置和固定菜单编排。除了任务用的精灵鹿角，也要解锁「不可思议炼金」并备好三颗可消耗的护石和足够的龙历院点数。
- **ESP32-S3-N16R8**：用数据线把板子标有 **COM** 或 **UART** 的接口接到电脑，原生 USB 口可留空。首次使用请按[固件烧录说明](docs/mhxx-route.md#烧录固件)操作。已刷好工作台固件的板子换电脑无需重刷。
- **Windows 或 macOS 电脑**：需要 Python 3.11 或更新版本。工作台在电脑本地运行，不需要采集卡或浏览器串口权限。

## 启动工作台

### Windows

在 GitHub 上下载源码 ZIP，解压到可写目录，双击 `start-windows.cmd`。首次运行会创建虚拟环境并联网安装 pyserial，随后打开 <http://127.0.0.1:8765>。保留命令窗口，结束时按 **Ctrl+C**。

在「设备管理器 → 端口（COM 和 LPT）」查看插上开发板后新增的端口。如果工作台没有列出它，在解压目录打开 PowerShell，把 `COM12` 换成实际编号：

~~~powershell
.\start-windows.cmd --serial-port COM12
~~~

Windows 的串口选择、检测和重试已通过模拟 COM 端口验证，尚未在 Windows 实机上验证。更多见 [Windows 使用说明](docs/windows-workbench.md)。

### macOS

在源码目录运行：

~~~sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pc.charm_web --open-browser
~~~

如果没有自动列出开发板，可用 `.venv/bin/python -m pc.controller ports` 对比插拔前后的端口，再用 `--serial-port /dev/cu.usbserial-0001` 指定实际设备名。

## 跑一轮自动炼金

1. 在 Switch 2 上打开「手柄 → 更改握法/顺序」，让 ESP32 完成配对。关闭占用串口的 Arduino 串口监视器等程序，在工作台选择端口并点「检测」，确认显示「手柄已就绪」。
2. 从护石清单选择目标。「目标参数」会根据目标帧估算 Continue 的 A/B 次数和等待时间，第一次使用也能直接开始。不必先录历史或手动填参数。有已确认的历史时，工作台会优先用实测结果修正。参数也可手动调整；「选人确认等待」可用秒或帧，由 ESP32 按每秒 30 帧换算。
3. 完全关闭游戏，在 Switch 主界面选中游戏图标，点「开始自动炼金」。ESP32 会打开游戏，按参数读档，提交炼金，完成鹿角任务，再回村鉴定。路线按预设按钮操作；如果游戏实际画面不符，点「停止」并检查现场。
4. 路线在任务结算时选择「不保存」。看到鉴定结果后先录入第一颗护石。游戏仍在前台时，点「退出重试」会关闭游戏并用页面上的最新参数开始下一轮。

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

历史的「距目标（帧）」为 **实际帧 − 目标帧**：正数表示偏晚，负数表示偏早。把一条记录设为参考会刷新下一轮的自动参数，也可恢复自动参考。自动计算通常用选人等待做细调，用 A/B 次数做粗调；手动模式则使用表单中的参数。

- **已用时间**：从板子发出打开游戏的第一个 A 开始，到发出确认投入护石的 A 为止；退出旧游戏和后续任务不计入。
- **A/B 连按进度**：显示已开始轮数与本轮计划轮数。每轮额外推进约 700 乱数帧；下发 4 轮时，这一栏约为 +2,800 帧。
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
