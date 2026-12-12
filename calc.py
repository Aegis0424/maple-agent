import csv
import math
import re

STAT_KEYS = ["main", "main_pct", "att", "att_pct", "boss", "dmg", "ied", "crit_dmg", "final_dmg"]
SUB_OF = {"STR": "DEX", "DEX": "STR", "INT": "LUK", "LUK": "DEX"}
NO_SWAP = ("리스트레인트 링", "컨티뉴어스 링")
DAWN_SET = ("가디언 엔젤 링", "데이브레이크 펜던트", "트와일라이트 마크", "에스텔라 이어링")

_LINE = re.compile(r"^(?P<name>.+?)\s*:?\s*\+(?P<val>\d+(?:\.\d+)?)(?P<pct>%?)$")
_PER_LEVEL = re.compile(r"캐릭터 기준 (?P<n>\d+)레벨 당 (?P<stat>\w+)\s*:?\s*\+(?P<val>\d+)")


def empty() -> dict:
    return {k: 0.0 for k in STAT_KEYS}


def parse_line(line: str, main: str, level: int = 280) -> dict:
    out = empty()
    if not line:
        return out
    line = line.strip()
    m = _PER_LEVEL.match(line)
    if m:
        if m["stat"] == main:
            out["main"] = int(m["val"]) * (level // int(m["n"]))
        return out
    m = _LINE.match(line)
    if not m:
        return out
    name, val, pct = m["name"].strip(), float(m["val"]), bool(m["pct"])
    att_name = "마력" if main == "INT" else "공격력"
    if name == main:
        out["main_pct" if pct else "main"] = val
    elif name == "올스탯":
        out["main_pct" if pct else "main"] = val
    elif name == att_name:
        out["att_pct" if pct else "att"] = val
    elif name.startswith("보스 몬스터"):
        out["boss"] = val
    elif name == "데미지" and pct:
        out["dmg"] = val
    elif name.startswith("몬스터 방어율 무시"):
        out["ied"] = val
    elif name == "크리티컬 데미지":
        out["crit_dmg"] = val
    return out


def add(a: dict, b: dict, sign: float = 1.0) -> dict:
    out = dict(a)
    for k in STAT_KEYS:
        if k == "ied":
            ia, ib = a[k] / 100, b[k] / 100
            out[k] = (1 - (1 - ia) * (1 - ib)) * 100 if sign > 0 else (1 - (1 - ia) / max(1e-9, 1 - ib)) * 100
        else:
            out[k] = a[k] + sign * b[k]
    return out


def item_options(item: dict, main: str, level: int) -> dict:
    tot = item.get("item_total_option") or {}
    att_key = "magic_power" if main == "INT" else "attack_power"
    o = empty()
    o["main"] = float(tot.get(main.lower(), 0) or 0)
    o["main_pct"] = float(tot.get("all_stat", 0) or 0)
    o["att"] = float(tot.get(att_key, 0) or 0)
    o["boss"] = float(tot.get("boss_damage", 0) or 0)
    o["dmg"] = float(tot.get("damage", 0) or 0)
    o["ied"] = float(tot.get("ignore_monster_armor", 0) or 0)
    for key in ("potential_option_1", "potential_option_2", "potential_option_3",
                "additional_potential_option_1", "additional_potential_option_2", "additional_potential_option_3"):
        o = add(o, parse_line(item.get(key) or "", main, level))
    return o


def listing_options(row, main: str) -> dict:
    k = main.lower()
    o = empty()
    o["main"] = float(row[f"{k}_flat"])
    o["main_pct"] = float(row[f"{k}_pct"]) + float(row["all_pct"])
    o["att"] = float(row["matk" if main == "INT" else "atk"])
    o["att_pct"] = float(row["matk_pct" if main == "INT" else "atk_pct"])
    o["boss"] = float(row["boss"])
    o["dmg"] = float(row["dmg"])
    o["ied"] = float(row["ied"])
    o["crit_dmg"] = float(row["cd"])
    return o


def set_row_options(row) -> dict:
    o = empty()
    o["main"] = float(row["주스탯"]) + float(row["올스탯"])
    o["att"] = float(row["공마"])
    o["boss"] = float(row["보공%"])
    o["ied"] = float(row["방무%"])
    o["dmg"] = float(row["데미지%"])
    o["crit_dmg"] = float(row["크뎀%"])
    return o


INNER_MAIN_PCT = 15.0


def base_profile(final: dict, items: list[dict], main: str, level: int, unaffected: float = 0.0) -> dict:
    total = empty()
    for it in items:
        total = add(total, item_options(it, main, level))
    return {
        "M": final["main"], "S": final["sub"], "A": final["att"],
        "D": final["dmg"], "B": final["boss"], "I": final["ied"],
        "CD": final["crit_dmg"], "F": final["final_dmg"],
        "P": total["main_pct"] + INNER_MAIN_PCT, "AP": total["att_pct"], "U": unaffected,
    }


def damage(p: dict, boss_def: float = 3.8) -> float:
    def_factor = max(0.01, 1 - boss_def * (1 - p["I"] / 100))
    return ((4 * p["M"] + p["S"]) * p["A"] * (1 + (p["D"] + p["B"]) / 100)
            * (1.35 + p["CD"] / 100) * (1 + p["F"] / 100) * def_factor)


def apply(p: dict, delta: dict) -> dict:
    q = dict(p)
    m_base = (p["M"] - p.get("U", 0)) / (1 + p["P"] / 100)
    a_base = p["A"] / (1 + p["AP"] / 100)
    q["M"] = (p["M"] + delta["main"] * (1 + p["P"] / 100) + max(m_base, 0) * delta["main_pct"] / 100
              + delta.get("main_np", 0.0))
    q["U"] = p.get("U", 0) + delta.get("main_np", 0.0)
    q["P"] = p["P"] + delta["main_pct"]
    q["A"] = p["A"] + delta["att"] * (1 + p["AP"] / 100) + a_base * delta["att_pct"] / 100
    q["AP"] = p["AP"] + delta["att_pct"]
    q["D"] = p["D"] + delta["dmg"]
    q["B"] = p["B"] + delta["boss"]
    q["CD"] = p["CD"] + delta["crit_dmg"]
    q["F"] = (1 + p["F"] / 100) * (1 + delta["final_dmg"] / 100) * 100 - 100
    if delta["ied"] >= 0:
        q["I"] = (1 - (1 - p["I"] / 100) * (1 - delta["ied"] / 100)) * 100
    else:
        q["I"] = (1 - (1 - p["I"] / 100) / max(1e-9, 1 + delta["ied"] / 100)) * 100
    return q


def swap_delta(old: dict, new: dict) -> dict:
    d = empty()
    d["main_np"] = new.get("main_np", 0.0) - old.get("main_np", 0.0)
    for k in STAT_KEYS:
        if k == "ied":
            continue
        d[k] = new[k] - old[k]
    io, inew = old["ied"] / 100, new["ied"] / 100
    if inew >= io:
        d["ied"] = (1 - (1 - inew) / max(1e-9, 1 - io)) * 100
    else:
        d["ied"] = ((1 - io) / max(1e-9, 1 - inew) - 1) * 100
    return d


def ratio(p: dict, delta: dict, boss_def: float = 3.8) -> float:
    return damage(apply(p, delta), boss_def) / damage(p, boss_def)


class HwCurve:
    def __init__(self, path):
        import numpy as np
        rows = [r for r in csv.reader(open(path, encoding="utf-8-sig")) if r and not r[0].startswith("#")][1:]
        self.h = np.array([float(r[0]) for r in rows])
        self.g = np.array([float(r[1]) for r in rows])
        self.lnh = np.log(self.h)
        self.s0 = (self.g[1] - self.g[0]) / (self.lnh[1] - self.lnh[0])
        self.s1 = (self.g[-1] - self.g[-2]) / (self.lnh[-1] - self.lnh[-2])

    def lnG(self, x):
        import numpy as np
        x = np.asarray(x, dtype=float)
        out = np.interp(x, self.h, self.g)
        out = np.where(x < self.h[0], self.g[0] + self.s0 * (np.log(x) - self.lnh[0]), out)
        out = np.where(x > self.h[-1], self.g[-1] + self.s1 * (np.log(x) - self.lnh[-1]), out)
        return float(out) if out.ndim == 0 else out

    def inv(self, lng):
        import numpy as np
        y = np.asarray(lng, dtype=float)
        out = np.interp(y, self.g, self.h)
        out = np.where(y < self.g[0], self.h[0] * np.exp((y - self.g[0]) / self.s0), out)
        out = np.where(y > self.g[-1], self.h[-1] * np.exp((y - self.g[-1]) / self.s1), out)
        return float(out) if out.ndim == 0 else out

    def scale(self, hh: float, damage_ratio: float) -> float:
        return self.inv(self.lnG(hh) + math.log(damage_ratio))

    def ratio(self, hh, h100):
        import numpy as np
        r = np.exp(self.lnG(hh) - self.lnG(h100))
        return float(r) if np.ndim(r) == 0 else r


ARC_RATIO = [0.1, 0.3, 0.5, 0.7, 1.0, 1.1, 1.3, 1.5]
ARC_FACTOR = [0.1, 0.3, 0.6, 0.7, 0.8, 1.0, 1.1, 1.3, 1.5]


def authentic_factor(have: int, need: int) -> float:
    d = have - need
    if d >= 0:
        return 1 + 0.05 * min(5, d // 10)
    s = -d
    if s >= 100:
        return 0.05
    return max(0.05, 1 - 0.1 * math.ceil(s / 10))


def arcane_factor(have: int, need: int) -> float:
    r = have / need
    i = 0
    while i < len(ARC_RATIO) and r >= ARC_RATIO[i]:
        i += 1
    return ARC_FACTOR[i]


def force_rel(kind: str, have: int, need: int, auth_gap: int = 50, arc_ref: int = 1350) -> float:
    if kind == "어센틱":
        return authentic_factor(have, need) / authentic_factor(need + auth_gap, need)
    if kind == "아케인":
        return arcane_factor(have, need) / arcane_factor(arc_ref, need)
    return 1.0


_EFFECT = re.compile(r"^(.+?)\s*:?\s*\+?([\d.]+)\s*(%)?\s*(증가)?$")
_STAT_ALIAS = {"STR": "STR", "힘": "STR", "DEX": "DEX", "덱스": "DEX", "INT": "INT", "인트": "INT", "LUK": "LUK", "럭": "LUK"}


def effect_line(text: str, main: str, stats_non_pct: bool) -> dict:
    out = empty()
    out["main_np"] = 0.0
    line = (text or "").strip()
    if not line or "만큼" in line or "당 " in line:
        return out
    m = _EFFECT.match(line)
    if not m:
        return out
    v, pct = float(m.group(2)), bool(m.group(3))
    att_name = "마력" if main == "INT" else "공격력"
    for n in [x.strip() for x in re.split(r",|과 |와 ", m.group(1)) if x.strip()]:
        if n in _STAT_ALIAS or n in ("모든 능력치", "올스탯"):
            if n in _STAT_ALIAS and _STAT_ALIAS[n] != main:
                continue
            if pct:
                out["main_pct"] += v
            elif stats_non_pct:
                out["main_np"] += v
            else:
                out["main"] += v
        elif n == att_name:
            out["att_pct" if pct else "att"] += v
        elif n == "보스 몬스터 공격 시 데미지":
            out["boss"] += v
        elif n == "데미지":
            out["dmg"] += v
        elif n == "크리티컬 데미지":
            out["crit_dmg"] += v
        elif n in ("방어율 무시", "몬스터 방어율 무시"):
            out["ied"] = (1 - (1 - out["ied"] / 100) * (1 - v / 100)) * 100
    return out


def add_effect(a: dict, b: dict) -> dict:
    out = add(a, b)
    out["main_np"] = a.get("main_np", 0.0) + b.get("main_np", 0.0)
    return out


def hyper_effect(hyper: dict, preset, main: str) -> dict:
    tot = empty()
    tot["main_np"] = 0.0
    for h in (hyper or {}).get(f"hyper_stat_preset_{preset}") or []:
        typ = h.get("stat_type") or ""
        num = re.search(r"([\d.]+)", h.get("stat_increase") or "")
        if not num:
            continue
        v = float(num.group(1))
        e = empty()
        e["main_np"] = 0.0
        if typ == main:
            e["main_np"] = v
        elif typ == "크리티컬 데미지":
            e["crit_dmg"] = v
        elif typ == "방어율 무시":
            e["ied"] = v
        elif typ == "데미지":
            e["dmg"] = v
        elif typ == "보스 몬스터 공격 시 데미지 증가":
            e["boss"] = v
        elif typ == "공격력/마력":
            e["att"] = v
        else:
            e = effect_line(h.get("stat_increase") or "", main, True)
        tot = add_effect(tot, e)
    return tot


def ability_effect(ability: dict, preset, main: str) -> dict:
    tot = empty()
    tot["main_np"] = 0.0
    for a in ((ability or {}).get(f"ability_preset_{preset}") or {}).get("ability_info") or []:
        tot = add_effect(tot, effect_line(a.get("ability_value") or "", main, False))
    return tot


def union_effect(raider: dict, preset, main: str) -> dict:
    tot = empty()
    tot["main_np"] = 0.0
    p = (raider or {}).get(f"union_raider_preset_{preset}") or {}
    for key in ("union_raider_stat", "union_occupied_stat"):
        for s in p.get(key) or []:
            tot = add_effect(tot, effect_line(s, main, True))
    return tot


LABEL_SLOTS = ("무기", "모자", "망토", "장갑", "상의")
_PLUS = [(0, 0), (10, 15), (20, 40), (30, 65), (40, 90), (60, 140)]


def master_label(n: int, plus: bool) -> dict:
    o = empty()
    o["main_np"] = 0.0
    n = max(0, min(5, n))
    o["att"] = 30 if n >= 1 else 0
    o["main"] = 30 * max(0, min(n, 4) - 1) if n >= 2 else 0
    if n >= 3:
        o["main"] += 5
        o["att"] += 3
    if n >= 5:
        o["main"] += 5
        o["att"] += 4
    if plus and n > 0:
        o["att"] += _PLUS[n][0]
        o["main"] += _PLUS[n][1]
    return o
