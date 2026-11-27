# MHGU · Switch 2 手柄控制

Mac 通过 USB-UART 向 ESP32-S3-N16R8 发命令，ESP32 作为蓝牙手柄连接 Switch 2。固件使用 [espp/switch2_pro v1.4.8](https://components.espressif.com/components/espp/switch2_pro/versions/1.4.8/readme) 的配对、重连和输入报告功能。当前阶段用于在 Switch 2 的按键测试页面验证输入和停止行为。

## 1. 准备环境

安装 [ESP-IDF 6.1.1](https://docs.espressif.com/projects/esp-idf/en/v6.1.1/esp32s3/get-started/index.html)，为 ESP32-S3 安装工具链。按安装器提示激活环境，确认 `idf.py --version`。如果当前工作区已有本地工具链，可直接执行 `source .tooling/activate.zsh`。Mac 主控需要 Python 3.11 或以上。在仓库根目录执行：

~~~sh
uv venv --python 3.12
uv pip install -r requirements.txt
.venv/bin/python -m pc.controller ports
~~~

没有 uv 时，用 Python 3.11+ 执行 `python3 -m venv .venv` 和 `.venv/bin/python -m pip install -r requirements.txt`。

用可传输数据的 USB 线连接开发板上标有 **UART** 的接口。确认插拔时出现和消失的设备，再使用对应的 `/dev/cu.*` 名称。原生 USB 接口输出固件日志；UART 接口接收下面的主控命令。

## 2. 验证原版手柄

设置 `PORT` 为上一步确认的设备。在仓库根目录构建：

~~~sh
idf.py -C firmware -B build-baseline -D IDF_TARGET=esp32s3 -D MHGU_BASELINE=ON build
idf.py -C firmware -B build-baseline -p "$PORT" flash
~~~

在 Switch 2 打开「手柄 → 更改握法/顺序」，等待配对。原版示例会发送 L+R 选择该手柄。进入「系统设置 → 手柄与感应器 → 测试输入设备 → 测试手柄按键」，按开发板的 BOOT 键，确认显示 A。重启开发板后确认可以重连。原版示例来自 [espp 的固定提交](https://github.com/esp-cpp/espp/tree/5cb701c8ae3e2e6e06200e9d3c98e7cb596399fe/components/switch2_pro/example)，许可证见 [UPSTREAM-LICENSE](firmware/UPSTREAM-LICENSE)。

## 3. 烧录串口控制固件

~~~sh
idf.py -C firmware -B build -D IDF_TARGET=esp32s3 -D MHGU_BASELINE=OFF build
idf.py -C firmware -B build -p "$PORT" flash
.venv/bin/python -m pc.controller --port "$PORT" ping
.venv/bin/python -m pc.controller --port "$PORT" status
~~~

待 `streaming` 为 `true`。若 Switch 2 提示按 L+R 选择手柄，在该页执行 `press L_R --confirm-screen`。在手柄测试页面验证 A、方向键和摇杆：

~~~sh
.venv/bin/python -m pc.controller --port "$PORT" press A --confirm-screen
.venv/bin/python -m pc.controller --port "$PORT" sequence examples/input-test.json --confirm-screen
~~~

测试停止时，可在同一页面执行 `press A --hold-ms 5000 --confirm-screen`，分别在运行时按开发板 **BOOT**、在终端按 **Ctrl+C**、断开蓝牙，确认输入释放。空闲时 BOOT 仍映射为 A；运行期间 BOOT 取消本次动作。若 Mac 停止发送心跳，固件将在最后一次有效心跳约 2 秒后解除该动作。

## 串口协议

115200 baud，8N1。每行是一条 UTF-8 JSON 消息，以换行结尾，最多 2048 字节。每个请求包含正整数 `id` 和大写 `cmd`。固件原样返回有效的请求 ID，并用 `ok` 表示接受或拒绝。成功应答还包含 `connected`、`streaming`、`run_id` 和 `outcome`（`idle`、`running`、`done`、`stopped`、`disconnected`、`timed_out`）。

| 命令 | 参数或行为 |
| --- | --- |
| `PING` | 查询状态并续期当前动作；Mac 主控约每 200 ms 轮询 |
| `STATUS` | 查询状态，不续期 |
| `BUTTON` | 如 `{"id":7,"cmd":"BUTTON","button":"A","hold_ms":100}` |
| `RUN_SEQUENCE` | `steps` 为 1–16 个步骤，含释放间隔总计不超过 30 秒 |
| `STOP` / `RELEASE_ALL` | 取消整轮并清空输入，可在空闲时调用 |

一个步骤可为 `{"button":"LEFT","hold_ms":100}`、`{"stick":"LEFT","x":50,"y":0,"hold_ms":100}` 或 `{"wait_ms":250}`。按键和摇杆的 `hold_ms`、`gap_ms` 均为 40–5000 ms，`gap_ms` 默认 60 ms；摇杆坐标为 −100 到 100 的整数。固件完整验证序列后才开始执行，单轮结束或蓝牙断开后不会自行重放。

## 本机测试

~~~sh
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
sh tests/check-firmware-logic.sh
~~~

Python 用伪终端验证串口请求、应答和运行结束；C++ 测试覆盖输入释放、取消、断连、主控失联和无效 JSON。烧录、配对、按键和停止的实机表现需在开发板和 Switch 2 上验证。
