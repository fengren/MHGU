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

用可传输数据的 USB 线连接开发板上标有 **COM**（部分板子标为 **UART**）的接口。确认插拔时出现和消失的设备，再使用对应的 `/dev/cu.*` 名称。串口控制固件通过这个接口接收命令，并输出日志和应答；原生 **USB** 口可以留空。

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

未配对时，收到 `ok: true` 且 `connected`、`streaming` 均为 `false`，表示串口已通，手柄尚未连接。接上 Switch 2 后，在「手柄 → 更改握法/顺序」完成配对并等待 `streaming` 变为 `true`。若 Switch 2 提示按 L+R 选择手柄，在该页执行 `press L_R --confirm-screen`。在手柄测试页面验证 A、方向键和摇杆：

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

## 护石工作台

串口版固件烧录后，在仓库根目录运行：

~~~sh
.venv/bin/python -m pc.charm_web
~~~

打开 <http://127.0.0.1:8765>。如果某块板的 UART 口没被识别，可以用 `--serial-port /dev/cu.usbserial-0001` 指定实际设备。页面只监听本机，不需要浏览器串口权限。

1. 从清单选择目标。清单保留 [apmnnn/mhxx-rng 的原始护石表](https://github.com/apmnnn/mhxx-rng/blob/main/docs/charms.md)的技能、孔位、帧号、源表时间和命中帧数。本地副本及其 MIT 许可放在 [pc/data](pc/data)，版本见 [charms-revision.txt](pc/data/charms-revision.txt)。
2. 按照上游的[标题画面等待法](https://github.com/apmnnn/mhxx-rng#%E3%82%B9%E3%83%8A%E3%82%A4%E3%83%97%E5%85%A5%E9%96%802)做一轮校准。每轮从完全退出后重新启动游戏开始，使用相同的存档和炼金路线。手动试跑时，在「录入本轮结果」填入实测等待时间；也可先检测串口、确认主机停在存档确认页，点「开始定时试跑」。定时试跑不需要已有基准，ESP32 按 A 成功后，点「录入定时结果」会带入工作台的本轮倒计时。然后填入这批炼金结果的第一颗护石，选择匹配帧。工作台保存本轮结果，并显示与目标相差的帧数和下一轮建议。没有把握时可以只保存记录。刷新时恢复当前浏览器最近一条已确认记录，历史记录也可以重新用作基准。建议时间按「基准等待 +（目标帧 − 实测帧）÷ 推进率 + 微调」计算；30 帧/秒是初始值，MHGU 在 Switch 2 上需要实测。
3. 选择串口并检测。完成 Switch 2 配对后，启动游戏并选中存档，停在下一次按 A 才会读取的确认画面。就位后在页面勾选确认并开始倒计时；计时从点击开始起算，尽量与校准时使用的起点一致。
4. 倒计时期间保留工作台和游戏在运行，并避免两台设备休眠。Mac 负责长等待并检查手柄状态，ESP32 接手最后约 1.2 秒并按一次 A。可以在页面点停止；倒计时尚未交给 ESP32 时，开发板 BOOT 仍是普通 A 键，请用页面停止或在启动工作台的终端按 Ctrl+C。
5. 读取后沿校准时的路线手动完成炼金并核对结果。页面的「已发送 A 键」只表示该次按键完成。

反查使用与目标清单同一版本的 mhxx-rng 随机数和炼金数据，默认搜索第 0–10,000 帧，可调整至第 100,000 帧。技能支持中、英、日名称。更新数据时，取 [charms-revision.txt](pc/data/charms-revision.txt) 对应版本的 `mhxx-rng.ipynb`，运行 `python scripts/import_mhxx_calibration.py /path/to/mhxx-rng.ipynb`。

## 本机测试

~~~sh
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'
sh tests/check-firmware-logic.sh
~~~

Python 用伪终端验证串口请求、应答和运行结束；C++ 测试覆盖输入释放、取消、断连、主控失联和无效 JSON。烧录、配对、按键和停止的实机表现需在开发板和 Switch 2 上验证。
