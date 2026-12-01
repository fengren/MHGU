---
name: mhgu-control
description: Control the local MHGU/MHXX ESP32 charm workbench. Use when asked to find a target charm, preview timing, check the controller, start or retry one melding run, check progress, or stop. 用于查询护石、检测手柄、开始自动炼金、退出重试、查进度或停止。
---

# MHGU 护石控制

在连接 ESP32 的电脑上，从 MHGU 项目根目录运行 `python -m pc.charm_agent`。使用项目 Python：macOS 的 `.venv/bin/python` 或 Windows 的 `.venv-win\Scripts\python.exe`。命令返回 JSON，与网页共用本机工作台进度和停止入口。

如果服务未启动，按 [README](../../../README.md#启动工作台)启动并保留服务进程。默认访问 `127.0.0.1:8765`；自定义监听端口时，在子命令前加 `--http-port <端口>`。不要启动第二个工作台来控制同一个串口。

| 用户意图 | 子命令 |
| --- | --- |
| 查找护石 | `charms "连击4 痛击5"` |
| 查看预计等待和 A/B 次数 | `plan weathered-4723` |
| 列出或检测串口 | `ports` 或 `check --serial-port COM12` |
| 开始一轮 | `start weathered-4723 --confirm-screen` |
| 关闭当前游戏并重跑一轮 | `retry weathered-4723 --confirm-screen` |
| 查进度或停止 | `status` 或 `stop` |

- 目标可用清单 ID 或唯一目标帧。仅给技能或描述时先用 `charms` 核对技能、等级、孔位和种类；多个匹配时请用户选择。多个串口时用 `--serial-port` 指定设备；只列出一个时可省略。
- 启动前用 `check` 确认 `streaming` 和 `route_ready` 为真且 `busy` 为假；重试还需要 `retry_ready`。首次按[游戏内图文指南](../../../docs/gameplay-guide.md)检查：可可特村存档、包内第一页第一格精灵鹿角 ×3、可消耗护石 ×3、足够的龙历院点数和不可思议炼金。
- `--confirm-screen` 只在有用户授权执行且起始画面已确认时填写：`start` 要求游戏完全关闭且 HOME 高亮游戏图标；`retry` 要求游戏在前台且可以放弃未保存进度。用户已说清画面与准备状态时可以直接执行，无需重复确认。查询或预览请求不启动游戏。
- 默认用目标估算，可直接开首轮；浏览器的实测历史保存在浏览器内。用户提供现成的实测参数时，可用 `--timing-ms 267 4 4566`（Continue 等待毫秒、A/B 次数、读档前等待毫秒）。优先用 `plan` 核对。
- 开始或重试只提交一轮。收到受理后用 `status` 查看阶段和状态；请求结果不明时也先查状态，避免重复下发。若用户要求中止，直接用 `stop` 并查询是否已停止。板子报告完成后，由用户查看第一颗鉴定护石；工作台不能读取游戏画面。
