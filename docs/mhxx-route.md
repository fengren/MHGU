# MHXX 自动炼金路线：烧录与分段调试

硬件为 ESP32-S3-N16R8。电脑用数据线接开发板的 **COM／UART** 口，ESP32 通过蓝牙连 Switch 2。路线使用可可特村、下位 Lv1 鹿角缴纳任务和家中管家；任务结算时出售报酬并选择不保存。工作台不会识别游戏画面，运行前请核对存档的位置、菜单和物品。

## 烧录固件

已经刷好固件时，直接[启动工作台](../README.md#启动工作台)。如果是空板或固件版本太旧，下载完整仓库源码，安装并激活 [ESP-IDF 6.1.1](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32s3/get-started/index.html) 的 ESP32-S3 工具链。关闭占用串口的程序，在源码目录运行：

```powershell
idf.py -C firmware -B build -D IDF_TARGET=esp32s3 -D MHGU_BASELINE=OFF build
idf.py -C firmware -B build -p COM5 flash
```

把 `COM5` 换成实际端口。Windows 可在设备管理器查看编号，macOS 可用 `.venv/bin/python -m pc.controller ports` 找到 `/dev/cu.*` 设备。

通常不需要擦除全部闪存。如果停在 `Connecting…`，按住开发板 **BOOT**，轻按 **RST／EN**，松开 **BOOT**，再试一次。

烧录后启动工作台，点「检测」。串口返回 `"route_v2": true` 表示支持完整的板载路线；`"streaming": true` 表示手柄正在发送输入报告，才可运行路线。若尚未配对，在 Switch 2 打开「手柄 → 更改握法/顺序」。

## 先预览，再逐段核对

此处用 Windows 命令举例；macOS 可改用 `.venv/bin/python` 和实际串口名。工作台走板载完整路线，这个命令行工具用于分段排查，执行时请先关闭工作台。

```powershell
.\.venv-win\Scripts\python.exe -m pc.mhxx_route
```

| 阶段 | 运行前的起点 |
| --- | --- |
| `start` | 游戏已完全退出，Switch 首页高亮游戏图标 |
| `meld` | 刚读档，角色在可可特村原始位置，已准备三颗护石 |
| `quest` | 已炼金并结束与炼金婆婆的对话，角色停在婆婆处 |
| `appraise` | 任务结束后回到可可特村，角色停在返回位置 |

第一次建议只跑 `start`。确认起始画面后，再运行：

```powershell
.\.venv-win\Scripts\python.exe -m pc.mhxx_route --port COM5 --stage start --execute --confirm-screen
```

确认每一段都走对后，可用 `--stage all` 从游戏图标开始连续执行。发现画面走错时按 **Ctrl+C** 中止，再手动恢复到该阶段的起点。板上 BOOT 在单批输入正在执行时也能停止该批；完整路线运行期间优先用 Ctrl+C。

原草图默认 `--num-continue 0 --continue-wait-ms 14900 --wait-ms 0`。前者是 A/B 循环次数，两个等待参数分别对应 Continue 菜单、选人「是／否」画面；仍按原草图在长等待时每 5 秒短按一次 X。设备执行每批内部的时序，长路线分批会增加串口调度时间。`4723` 是原草图的目标帧注释，默认参数不保证命中；须用实际炼出的护石校准。
