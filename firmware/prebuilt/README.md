# ESP32-S3 预编译固件

[下载 mhgu-esp32s3.zip](https://raw.githubusercontent.com/fengren/MHGU/main/firmware/prebuilt/mhgu-esp32s3.zip) · [SHA-256 校验文件](https://raw.githubusercontent.com/fengren/MHGU/main/firmware/prebuilt/mhgu-esp32s3.zip.sha256)

固件适用于本项目的 **ESP32-S3-N16R8** 开发板。只需 Python 3.11 或更新版本和 esptool，无需安装 ESP-IDF。请连接板上标有 **COM／UART** 的接口，关闭工作台等占用串口的程序。完整解压 ZIP 后，在含 `flash_args` 的目录打开终端。

Windows PowerShell（将 `COM5` 替换为实际串口）：

```powershell
py -3 -m pip install esptool==5.7.0
py -3 -m esptool --chip esp32s3 --port COM5 write-flash "@flash_args"
```

macOS 使用 `python3` 或已装 esptool 的虚拟环境 Python，将串口改为实际的 `/dev/cu.*` 设备名。烧录后打开工作台并[检测手柄](https://github.com/fengren/MHGU#配对和检测)。

下载后如需校验，在解压前用 PowerShell 运行 `Get-FileHash .\mhgu-esp32s3.zip -Algorithm SHA256`，或在 macOS 运行 `shasum -a 256 mhgu-esp32s3.zip`，与上方校验文件对比。

## 构建信息

- 源码提交：[`7f48273`](https://github.com/fengren/MHGU/commit/7f48273f854aea9e86a463a3a400f4b0cdaf96c0)
- 工具链：ESP-IDF 6.1.1，目标 `esp32s3`，`MHGU_BASELINE=OFF`，使用仓库默认配置与依赖锁文件。
- `flash_args` 来自 ESP-IDF 构建输出，指定 DIO、80 MHz 和 4 MB 的固件闪存布局。三段独立写入，同布局升级时避开存放配对的 NVS 区域。
- ZIP 内的 `licenses/` 包含第三方许可证与声明。

| 地址 | 文件 |
| --- | --- |
| `0x0` | `bootloader/bootloader.bin` |
| `0x8000` | `partition_table/partition-table.bin` |
| `0x10000` | `mhgu_controller.bin` |
