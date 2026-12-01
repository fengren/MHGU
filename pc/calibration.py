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

from pc.charms import CATALOG, DATA, SKILLS, Charm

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
_SEED = (0x0194FD72, 0x79E6C985, 0x08DD9701, 0x41CFCE91)
_MASK = 0xFFFFFFFF


def _display_skill(skill_id: int) -> str:
    zh, _, ja = TABLES["skills"][skill_id]
    return SKILLS.get(ja, zh).replace("・", "·")


def catalog() -> dict:
    kinds = []
    for kind, (category, rarity) in KINDS.items():
        table = TABLES["kinds"][kind]
        first = {_display_skill(skill_id): (minimum, maximum) for skill_id, minimum, maximum in table["first"]}
        second = ({_display_skill(skill_id): (1, maximum) for skill_id, maximum in table["second"]}
                  if table["second_threshold"] < 100 else {})
        kinds.append({"id": kind, "name": f"{category}（稀有度 {rarity}）",
                      "first": list(first), "second": list(second),
                      "point_ranges": {"first": first, "second": second}})
    return {
        "max_frame": MAX_FRAME,
        "max_search_frames": MAX_SEARCH_FRAMES,
        "kinds": kinds,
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


def _step(state):
    x, w = state & _MASK, state >> 96
    t = (x ^ (x << 15)) & _MASK
    return (state >> 32) | ((w ^ (w >> 21) ^ t ^ (t >> 4)) << 96)


def _apply(columns, state):
    result = 0
    while state:
        bit = state & -state
        result ^= columns[bit.bit_length() - 1]
        state ^= bit
    return result


@lru_cache(maxsize=None)
def _jump_columns(power):
    # The RNG transition is linear over bits. Square it to skip 2**power steps.
    if power == 0:
        return tuple(_step(1 << bit) for bit in range(128))
    previous = _jump_columns(power - 1)
    return tuple(_apply(previous, column) for column in previous)


def _words(first=0):
    if first:
        state = sum(word << (32 * i) for i, word in enumerate(_SEED))
        for power in range(first.bit_length()):
            if first & (1 << power):
                state = _apply(_jump_columns(power), state)
        x, y, z, w = ((state >> shift) & _MASK for shift in (0, 32, 64, 96))
    else:
        x, y, z, w = _SEED
    while True:
        yield w
        t = (x ^ (x << 15)) & _MASK
        x, y, z, w = y, z, w, w ^ (w >> 21) ^ t ^ (t >> 4)


def search(payload: dict, *, target_range: tuple[int, int] | None = None) -> dict:
    kind = payload.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError("请选择炼出的护石种类。")
    slots = payload.get("slots")
    if target_range is not None:
        first, last = target_range
    elif payload.get("scope") == "global":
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


def _second_index(table, window, first_id):
    if window[2] % 100 >= table["second_threshold"]:
        index = window[3] % len(table["second"])
        if table["second"][index][0] != first_id:
            return index
    return None


def _slots(table, window, points1, maximum1, points2, maximum2):
    # A duplicate second skill is dropped, but its roll still shifts the slot roll.
    roll = window[5] if window[2] % 100 >= table["second_threshold"] else window[3]
    fill = (points1 * maximum2 + points2 * maximum1) * 10 // (maximum1 * maximum2)
    return bisect_right(table["slots"][fill - 1], roll % 100)


def charm_at(kind: str, frame: int) -> Charm:
    charm_id = f"{kind}-{frame}"
    if charm_id in CATALOG:
        return CATALOG[charm_id]
    table = TABLES["kinds"][kind]
    window = tuple(islice(_words(frame), 6))
    first_id, minimum1, maximum1 = table["first"][window[0] % len(table["first"])]
    points1 = window[1] % (maximum1 - minimum1 + 1) + minimum1
    second = _second_index(table, window, first_id)
    skills = f"{_display_skill(first_id)}{points1}"
    points2, maximum2 = 0, 1
    if second is not None:
        second_id, maximum2 = table["second"][second]
        points2 = window[4] % maximum2 + 1
        skills += f" {_display_skill(second_id)}{points2}"
    slots = _slots(table, window, points1, maximum1, points2, maximum2)
    minutes, seconds = divmod(frame // 30, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    source_time = f"{days}d {hours}h {minutes}m {seconds}s {frame % 30}f"
    return Charm(charm_id, kind, KINDS[kind][0], f"{skills} S{slots}", skills, slots, frame, source_time, None)


@lru_cache(maxsize=4)
def _matching_frames(kind, first, last, slots, skill1, points1, skill2, points2):
    table = TABLES["kinds"][kind]
    first_id, minimum1, maximum1 = table["first"][skill1]
    second_table = table["second"]
    maximum2 = second_table[skill2][1] if skill2 is not None else 1
    n1 = len(table["first"])
    values = _words(first)
    window = deque(islice(values, 5), maxlen=6)
    frames = []
    for frame, value in enumerate(islice(values, last - first + 1), start=first):
        window.append(value)
        if window[0] % n1 != skill1:
            continue
        if window[1] % (maximum1 - minimum1 + 1) + minimum1 != points1:
            continue
        if skill2 != _second_index(table, window, first_id):
            continue
        if skill2 is not None and window[4] % maximum2 + 1 != points2:
            continue
        if _slots(table, window, points1, maximum1, points2 or 0, maximum2) != slots:
            continue
        frames.append(frame)
    return tuple(frames)
