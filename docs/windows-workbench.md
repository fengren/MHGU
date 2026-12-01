# Windows 使用护石工作台

1. 安装 [Python 3.11 或更新版本](https://www.python.org/downloads/windows/)；如果安装器提供选项，勾选「Add Python to PATH」。
2. 将 GitHub 源码 ZIP 或 Windows 运行包完整解压到可写目录，双击 `start-windows.cmd`。首次启动会联网安装 pyserial，随后打开 <http://127.0.0.1:8765>。保留启动窗口；结束时在窗口中按 **Ctrl+C**。
3. 用数据线把 ESP32 上标有 **COM** 或 **UART** 的接口接到 Windows。在「设备管理器 → 端口（COM 和 LPT）」看插拔时新增的编号，例如 `COM12`。如果没有新增项，先确认数据线，再按开发板型号安装对应 USB 转串口驱动。
4. 关闭 Arduino 串口监视器等占用串口的程序。打开工作台，在下拉框选该编号，点「检测」。已配对 Switch 且显示「手柄已就绪」后，才开始炼金。

游戏存档和背包的准备步骤见[游戏内图文指南](gameplay-guide.md)。

同一块已刷入工作台固件的 ESP32 换到 Windows 电脑时无需重刷，也不用安装 Arduino 或 ESP-IDF。Windows 只通过串口发命令；ESP32 仍通过蓝牙连接 Switch。如果 ESP32 尚未刷入固件，参见[烧录步骤](mhxx-route.md)。运行包不含固件。

如果自动扫描没列出设备，在解压目录打开 PowerShell，把 `COM12` 换成设备管理器里的编号：

```powershell
.\start-windows.cmd --serial-port COM12
```

工作台默认按目标帧估算 A/B 次数，有适用的历史时按实测校准。在「目标参数」可以查看当前次数和依据。如需固定某个目标的次数，可加启动参数 `--pin-continue weathered-4723=4`，例如为第 4723 帧的风化护石固定 4 轮。

已有 Python、希望手动启动时，可以在解压目录执行以下命令。使用虚拟环境中的 Python，不需要修改 PowerShell 的执行策略：

```powershell
py -3 -m venv .venv-win
.\.venv-win\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-win\Scripts\python.exe -m pc.charm_web --open-browser
```

串口故障时，可以先关闭工作台，运行一次只读检测：

```powershell
.\.venv-win\Scripts\python.exe -m pc.controller --port COM12 status
```

`route_v2: true` 表示固件支持完整路线，`streaming: true` 表示手柄已连到 Switch。浏览器里的护石历史保存在原电脑、原浏览器地址下，运行包不会带走已有记录。
