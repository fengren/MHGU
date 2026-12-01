"""Read the pinned upstream charm table and resolve a measured timing plan."""

import math
import re
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).with_name("data")
TYPES = {
    "風化したお守り": ("weathered", "风化"),
    "古びたお守り": ("timeworn", "陈旧"),
    "光るお守り": ("shining", "发光"),
}
SKILLS = {
    "斬味": "斩味", "痛撃": "痛击", "連撃": "连击", "溜短": "蓄力缩短", "納刀": "纳刀",
    "貫強": "贯通强化", "会心": "会心", "達人": "达人", "龍攻": "龙攻", "攻撃": "攻击",
    "反動": "反动", "闘魂": "斗魂", "属攻": "属性攻击", "火攻": "火攻", "射法": "射法",
    "重強": "重击弹强化", "砲術": "炮术", "炎熱": "炎热", "鈍器": "钝器", "野草": "野草",
    "強追": "强击追加", "対防": "防御下降抗性", "ＫＯ": "击晕术", "ＳＰ": "风格强化持续",
}
MIN_DELAY_MS = 2000
MAX_DELAY_MS = 30 * 24 * 60 * 60 * 1000
SOURCE_REVISION = (DATA / "charms-revision.txt").read_text().strip()
SOURCE = f"https://github.com/apmnnn/mhxx-rng/blob/{SOURCE_REVISION}/docs/charms.md"


@dataclass(frozen=True)
class Charm:
    id: str
    kind: str
    category: str
    name: str
    skills: str
    slots: int
    frame: int
    source_time: str
    hit_frames: int | None


def parse_catalog(markdown: str) -> dict[str, Charm]:
    catalog = {}
    kind = category = ""
    for line in markdown.splitlines():
        if line.startswith("## "):
            kind, category = TYPES[line[3:].strip()]
        elif line.startswith("| ") and line[2:3].isdigit():
            frame_text, name, source_time, width = (part.strip() for part in line.strip("|").split("|"))
            frame = int(frame_text)
            skills, _, slots = name.rpartition(" S")
            if not kind or not skills or slots not in ("0", "1", "2", "3"):
                raise ValueError(f"invalid upstream charm entry: {line}")
            localized = re.sub(r"([^0-9 +\-]+)(?=-?\d)", lambda m: SKILLS.get(m[1], m[1]), skills)
            key = f"{kind}-{frame}"
            if key in catalog:
                raise ValueError(f"duplicate charm: {key}")
            catalog[key] = Charm(key, kind, category, name, localized, int(slots), frame, source_time, int(width))
    if not catalog:
        raise ValueError("upstream charm table is empty")
    return catalog


CATALOG = parse_catalog((DATA / "charms.md").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Plan:
    charm: Charm | None
    delay_ms: int


def calibration_trial(wait_ms) -> Plan:
    if type(wait_ms) is not int or not MIN_DELAY_MS <= wait_ms <= 60_000:
        raise ValueError("试跑等待须在 2–60 秒之间。")
    return Plan(None, wait_ms)


def calculate_plan(charm_id: str, calibration: dict) -> Plan:
    if not isinstance(charm_id, str) or charm_id not in CATALOG:
        raise ValueError("请选择清单中的护石。")
    if not isinstance(calibration, dict) or calibration.keys() != {"reference_frame", "reference_ms", "fps", "offset_ms"}:
        raise ValueError("请填写完整的实测基准。")
    frame, reference_ms, fps, offset = (
        calibration[key] for key in ("reference_frame", "reference_ms", "fps", "offset_ms")
    )
    if type(frame) is not int or not 0 <= frame <= 1_000_000_000:
        raise ValueError("基准帧须为 0 到 10 亿之间的整数。")
    if not all(type(value) in (int, float) and -10**12 <= value <= 10**12
               for value in (reference_ms, fps, offset)):
        raise ValueError("校准参数必须是有限数字。")
    if not 0 <= reference_ms <= MAX_DELAY_MS or not 1 <= fps <= 120 or not -60000 <= offset <= 60000:
        raise ValueError("基准用时需在 0–30 天，帧率 1–120，微调在 ±60 秒内。")
    charm = CATALOG[charm_id]
    delay = math.floor(reference_ms + (charm.frame - frame) * 1000 / fps + offset + 0.5)
    if not MIN_DELAY_MS <= delay <= MAX_DELAY_MS:
        raise ValueError("计算出的等待时间须在 2 秒到 30 天之间，请核对实测基准。")
    return Plan(charm, delay)
