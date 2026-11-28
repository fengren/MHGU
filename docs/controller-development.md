# 手柄调试与串口协议

开发调试需要完整仓库源码。日常运行使用[护石工作台](../README.md)。

## 串口协议

115200 baud，8N1。每行是一条 UTF-8 JSON 消息，以换行结尾，最多 2048 字节。每个请求包含正整数 `id` 和大写 `cmd`。固件原样返回有效的请求 ID，并用 `ok` 表示接受或拒绝。成功应答还包含 `connected`、`streaming`、`run_id` 和 `outcome`（`idle`、`running`、`done`、`stopped`、`disconnected`、`timed_out`）。

| 命令 | 参数或行为 |
| --- | --- |
| `PING` | 查询状态并续期当前动作；电脑端约每 200 ms 轮询 |
| `STATUS` | 查询状态，不续期 |
| `BUTTON` | 如 `{"id":7,"cmd":"BUTTON","button":"A","hold_ms":100}` |
| `RUN_SEQUENCE` | `steps` 为 1–16 个步骤，含释放间隔总计不超过 30 秒 |
| `RUN_MHXX_ROUTE` | 固件自行执行路线；参数为 `origin`（`home`、`continue`、`confirm`、`village` 或 `retry`）、`num_continue`（0–10000）、`continue_wait_ms`（0–900000），等待二选一：`wait_ms`（0–900000）或 `wait_frames`（0–27000，每秒 30 帧）。`origin: "confirm"` 从已核对的存档确认页开始，等待至少 2 秒（60 帧）再按一次 A。支持按帧等待的固件报告 `route_wait_frames`，在等待时回报 `route_phase`、`route_remaining_ms` 和 `route_remaining_frames`（未按帧等待时为 -1）。 |
| `STOP` / `RELEASE_ALL` | 取消整轮并清空输入，可在空闲时调用 |

一个步骤可为 `{"button":"LEFT","hold_ms":100}`、`{"stick":"LEFT","x":50,"y":0,"hold_ms":100}` 或 `{"wait_ms":250}`。`RUN_SEQUENCE` 支持在一步同时指定 `button` 和摇杆，例如按住 `R` 冲刺；`PLUS` 表示 `+` 键。按键和摇杆的 `hold_ms`、`gap_ms` 为 40–5000 ms，`gap_ms` 默认 60 ms；使用 `gap_ms:0` 可直接切到下一步而不插入释放间隔。摇杆坐标为 −100 到 100 的整数。固件完整验证序列后才开始执行，单轮结束或蓝牙断开后不会自行重放。

## 验证上游手柄示例

按[烧录说明](mhxx-route.md#烧录固件)准备 ESP-IDF 和串口。将 `PORT` 设为实际设备名。以下为 macOS 终端示例，在仓库根目录构建：

~~~sh
idf.py -C firmware -B build-baseline -D IDF_TARGET=esp32s3 -D MHGU_BASELINE=ON build
idf.py -C firmware -B build-baseline -p "$PORT" flash
~~~

在 Switch 2 打开「手柄 → 更改握法/顺序」，等待配对。原版示例会发送 L+R 选择该手柄。进入「系统设置 → 手柄与感应器 → 测试输入设备 → 测试手柄按键」，按开发板的 BOOT 键，确认显示 A。重启开发板后确认可以重连。原版示例来自 [espp 的固定提交](https://github.com/esp-cpp/espp/tree/5cb701c8ae3e2e6e06200e9d3c98e7cb596399fe/components/switch2_pro/example)，许可证见源码目录下的 `firmware/UPSTREAM-LICENSE`。
