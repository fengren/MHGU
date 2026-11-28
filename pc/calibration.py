"""Find the frame of the first charm in a melding batch.

RNG and charm generation adapted from apmnnn/mhxx-rng at the pinned
charms-revision.txt commit. See data/mhxx-rng-LICENSE (MIT).
"""

import json
from bisect import bisect_right
from collections import deque
from functools import lru_cache
from itertools import islice
from unicodedata import normalize

from pc.charms import DATA, SKILLS

TABLES = json.loads((DATA / "mhxx-calibration.json").read_text(encoding="utf-8"))
KINDS = {
    "weathered": ("风化", "8–10"),
    "timeworn": ("陈旧", "5–7"),
    "shining": ("发光", "3–4"),
    "mystery": ("谜之", "1–2"),
}
MAX_FRAME = 10_000_000
MAX_SEARCH_FRAMES = 1_000_000
RESULT_LIMIT = 30


def _display_skill(skill_id: int) -> str:
    zh, _, ja = TABLES["skills"][skill_id]
    return SKILLS.get(ja, zh).replace("・", "·")


def catalog() -> dict:
    return {
        "max_frame": MAX_FRAME,
        "max_search_frames": MAX_SEARCH_FRAMES,
        "kinds": [
            {"id": kind, "name": f"{category}（稀有度 {rarity}）",
             "first": [_display_skill(row[0]) for row in TABLES["kinds"][kind]["first"]],
             "second": [_display_skill(row[0]) for row in TABLES["kinds"][kind]["second"]]}
            for kind, (category, rarity) in KINDS.items()
        ],
    }


def _key(name: str) -> str:
    return normalize("NFKC", name).strip().casefold()


def _skill(value, choices, label):
    if isinstance(value, str):
        key = _key(value)
        for index, (skill_id, *bounds) in enumerate(choices):
            zh, en, ja = TABLES["skills"][skill_id]
            if key in {_key(name) for name in (zh, en, ja, _display_skill(skill_id))}:
                return index, bounds
    raise ValueError(f"请填写该类护石的{label}名称，可使用中文、英文或日文。")


def _words():
    x, y, z, w = 0x0194FD72, 0x79E6C985, 0x08DD9701, 0x41CFCE91
    while True:
        yield w
        t = (x ^ (x << 15)) & 0xFFFFFFFF
        x, y, z, w = y, z, w, w ^ (w >> 21) ^ t ^ (t >> 4)


def search(payload: dict) -> dict:
    kind = payload.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError("请选择炼出的护石种类。")
    slots = payload.get("slots")
    if payload.get("scope") == "global":
        first, last = 0, MAX_FRAME
    else:
        first, last = payload.get("first"), payload.get("last")
        if type(first) is not int or type(last) is not int or not 0 <= first <= last <= MAX_FRAME:
            raise ValueError(f"搜索范围必须在第 0–{MAX_FRAME:,} 帧之间，且起点不能超过终点。")
        if last - first + 1 > MAX_SEARCH_FRAMES:
            raise ValueError(f"一次最多反查 {MAX_SEARCH_FRAMES:,} 帧；请缩小范围，或切换全局反查。")
    offset = payload.get("offset", 0)
    if type(offset) is not int or not 0 <= offset <= MAX_FRAME:
        raise ValueError("候选帧的分页位置无效。")
    if type(slots) is not int or not 0 <= slots <= 3:
        raise ValueError("孔位必须为 0–3。")

    table = TABLES["kinds"][kind]
    skill1, (minimum1, maximum1) = _skill(payload.get("skill1"), table["first"], "第一技能")
    points1 = payload.get("points1")
    if type(points1) is not int or not minimum1 <= points1 <= maximum1:
        raise ValueError(f"该第一技能的点数为 {minimum1}–{maximum1}。")
    skill2, points2 = None, payload.get("points2")
    if payload.get("skill2") not in ("", None):
        skill2, (maximum2,) = _skill(payload["skill2"], table["second"], "第二技能")
        if type(points2) is not int or not 1 <= points2 <= maximum2:
            raise ValueError(f"该第二技能的点数为 1–{maximum2}。")
    elif points2 is not None:
        raise ValueError("没有第二技能时，第二技能点数留空。")

    frames = _matching_frames(kind, first, last, slots, skill1, points1, skill2, points2)
    first_id = table["first"][skill1][0]
    skills = f"{_display_skill(first_id)}{points1}"
    if skill2 is not None:
        skills += f" {_display_skill(table['second'][skill2][0])}{points2}"
    return {"frames": list(frames[offset:offset + RESULT_LIMIT]), "count": len(frames),
            "observed": {"category": KINDS[kind][0], "skills": skills, "slots": slots}}


@lru_cache(maxsize=4)
def _matching_frames(kind, first, last, slots, skill1, points1, skill2, points2):
    table = TABLES["kinds"][kind]
    first_id, minimum1, maximum1 = table["first"][skill1]
    second_table = table["second"]
    maximum2 = second_table[skill2][1] if skill2 is not None else 1
    n1, n2 = len(table["first"]), len(second_table)
    threshold = table["second_threshold"]
    values = islice(_words(), first, None)
    window = deque(islice(values, 5), maxlen=6)
    frames = []
    for frame, value in enumerate(islice(values, last - first + 1), start=first):
        window.append(value)
        if window[0] % n1 != skill1:
            continue
        if window[1] % (maximum1 - minimum1 + 1) + minimum1 != points1:
            continue
        roll = window[3]
        fill = points1 * 10 // maximum1
        actual_second = None
        if window[2] % 100 >= threshold:
            other = window[3] % n2
            roll = window[5]
            # The game drops the second skill if it duplicates the first.
            if second_table[other][0] != first_id:
                actual_second = other
        if skill2 != actual_second:
            continue
        if skill2 is not None:
            if window[4] % maximum2 + 1 != points2:
                continue
            fill = (points1 * maximum2 + points2 * maximum1) * 10 // (maximum1 * maximum2)
        if bisect_right(table["slots"][fill - 1], roll % 100) != slots:
            continue
        frames.append(frame)
    return tuple(frames)
