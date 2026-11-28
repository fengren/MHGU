"""Discover and validate local USB-UART port names on supported hosts."""

import os
import re
from pathlib import Path

from serial.tools.list_ports import comports

IS_WINDOWS = os.name == "nt"
COM_PORT = re.compile(r"COM[1-9][0-9]*", re.ASCII | re.IGNORECASE)
DEVICE_PATH = re.compile(r"/dev/[A-Za-z0-9._-]+")


def explicit_port(value: str) -> str:
    if IS_WINDOWS and COM_PORT.fullmatch(value):
        return value.upper()
    if not IS_WINDOWS and DEVICE_PATH.fullmatch(value):
        return value
    example = "COM5" if IS_WINDOWS else "/dev/cu.usbserial-0001"
    raise ValueError(f"请输入本机串口名称，例如 {example}。")


def workbench_ports(explicit: list[str]) -> dict[str, str]:
    ports = {}
    for info in comports():
        if IS_WINDOWS:
            # Some virtual COM ports and drivers do not report a USB VID.
            if COM_PORT.fullmatch(info.device):
                ports[info.device.upper()] = "USB 转串口" if info.vid is not None else "串口"
        elif info.vid is not None or re.search(r"/(?:cu|tty)\.(?:usbserial|wchusbserial|SLAB_USB)", info.device):
            ports[info.device] = "USB 转串口"
    for name in explicit:
        # A Windows COM name cannot be checked with Path.exists(); opening it is the check.
        if IS_WINDOWS or Path(name).exists():
            ports.setdefault(name, "指定串口")
    return ports
