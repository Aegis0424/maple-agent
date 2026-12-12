import itertools
import math

import numpy as np
import pandas as pd

import anchors
import calc
import character
import data_loader as dl

CONTEXT = {"api_key": None, "prefer_snapshot": False, "tariff": False, "preset": None, "label_n": 0,
           "label_plus": False, "hexa_cap": None, "anchor_session": {}, "persist_names": set()}
CHARTS: dict[str, dict] = {}
_chart_seq = itertools.count(1)

SLOT_GROUPS = {"반지": ["반지1", "반지2", "반지3", "반지4"], "펜던트": ["펜던트", "펜던트2"]}


def set_of(name: str) -> tuple[str, bool]:
    for kw, s, lucky in dl.set_keywords():
        if kw in name:
            return s, lucky
    return "", False


_setups: dict = {}


def _totals(ch: dict, items: list[dict]) -> dict:
    tot = calc.empty()
    for it in items:
        tot = calc.add(tot, calc.item_options(it, ch["main"], ch["level"]))
    return calc.add(tot, _set_bonus(items))


def _effects(ch: dict, kind: str, preset) -> dict:
    fn = {"hyper": calc.hyper_effect, "ability": calc.ability_effect, "union": calc.union_effect}[kind]
    return fn(ch.get(kind), preset, ch["main"]) if preset else calc.empty() | {"main_np": 0.0}


def _preset_opts(ch: dict, kind: str) -> tuple[int, list[int]]:
    raw = ch.get(kind) or {}
    if kind == "hyper":
        act, has = int(raw.get("use_preset_no") or 0), [p for p in (1, 2, 3) if raw.get(f"hyper_stat_preset_{p}")]
    elif kind == "ability":
        act = int(raw.get("preset_no") or 0)
        has = [p for p in (1, 2, 3) if (raw.get(f"ability_preset_{p}") or {}).get("ability_info")]
    else:
        act = int(raw.get("use_preset_no") or 0)
        has = [p for p in (1, 2, 3, 4, 5) if (raw.get(f"union_raider_preset_{p}") or {}).get("union_raider_stat")]
    opts = has if act else []
    if act not in opts:
        opts.append(act)
    return act, opts


def boss_setup(ch: dict, override: int | None = None, label_n: int = 0, label_plus: bool = False) -> dict:
    key = (ch["name"], ch.get("date"), ch["source"], override, label_n, label_plus)
    if key in _setups:
        return _setups[key]
    active = ch["active_preset"]
    base_items = ch["presets"].get(active, ch["items"])
    p0 = calc.base_profile(ch["final"], base_items, ch["main"], ch["level"], ch.get("unaffected_main", 0))
    opts = [override] if override in ch["presets"] else list(ch["presets"]) or [active]
    seeded = [k for k in opts if any(i.get("item_name") in calc.NO_SWAP for i in ch["presets"].get(k, []))]
    if seeded and len(seeded) < len(opts):
        opts = seeded
    base_tot = _totals(ch, base_items)
    kinds = {k: _preset_opts(ch, k) for k in ("hyper", "ability", "union")}
    act_eff = {k: _effects(ch, k, kinds[k][0]) for k in kinds}
    label = calc.master_label(label_n, label_plus)
    scores = {}
    for e in opts:
        items = ch["presets"].get(e, base_items)
        eq = calc.swap_delta(base_tot, _totals(ch, items))
        for h in kinds["hyper"][1]:
            for ab in kinds["ability"][1]:
                for u in kinds["union"][1]:
                    d = calc.add_effect(eq, label)
                    for k, pick in (("hyper", h), ("ability", ab), ("union", u)):
                        if pick != kinds[k][0]:
                            d = calc.add_effect(d, calc.swap_delta(act_eff[k], _effects(ch, k, pick)))
                    scores[(e, h, ab, u)] = (calc.ratio(p0, d), d, items)
    act_key = (active, kinds["hyper"][0], kinds["ability"][0], kinds["union"][0])
    best = max(scores, key=lambda k: (round(scores[k][0], 9), k == act_key))
    r, delta, items = scores[best]
    out = dict(ch)
    eq_scores = {}
    for k, v in scores.items():
        eq_scores[k[0]] = max(eq_scores.get(k[0], -1e9), round((v[0] - 1) * 100, 2))
    out.update(preset=best[0], items=items, profile=calc.apply(p0, delta), preset_scores=eq_scores,
               preset_mode="지정" if override in ch["presets"] else "자동",
               boss_presets={"장비": best[0], "하이퍼": best[1] or "-", "어빌": best[2] or "-", "유니온": best[3] or "-"},
               active_presets={"장비": active, "하이퍼": kinds["hyper"][0] or "-", "어빌": kinds["ability"][0] or "-",
                               "유니온": kinds["union"][0] or "-"},
               master_label=(label_n, label_plus))
    _setups[key] = out
    return out


def _char(name: str) -> dict:
    ch = character.load(name, CONTEXT.get("api_key"), CONTEXT.get("prefer_snapshot", False))
    return boss_setup(ch, CONTEXT.get("preset"), CONTEXT.get("label_n", 0), CONTEXT.get("label_plus", False))


def anchor_of(name: str) -> dict | None:
    ch = _char(name)
    return anchors.current(ch, CONTEXT["anchor_session"], dl.curve())


def save_anchor(name: str, site_hwansan: float) -> dict:
    ch = _char(name)
    return anchors.save(ch, site_hwansan, CONTEXT["anchor_session"], name in CONTEXT["persist_names"])


def delete_anchor(name: str):
    anchors.delete(name, CONTEXT["anchor_session"], name in CONTEXT["persist_names"])


def _profile(ch: dict) -> dict:
    return dict(ch["profile"])


def search_guide(query: str, k: int = 3, *, index) -> dict:
    return {"results": [{"doc": c["doc"], "section": c["section"], "title": c["title"], "text": c["text"][:900]}
                        for c in index.search(query, k)]}


def get_character(name: str) -> dict:
    ch = _char(name)
    return {
        "name": ch["name"], "job": ch["job"], "group": ch["group"], "level": ch["level"], "main_stat": ch["main"],
        "final": {k: round(v, 2) for k, v in ch["final"].items()},
        "arcane_force": ch["arcane_force"], "authentic_force": ch["authentic_force"], "preset": ch["preset"],
        "active_preset": ch["active_preset"], "preset_mode": ch["preset_mode"],
        "preset_damage_vs_active_pct": ch["preset_scores"],
        "items": [{"slot": i.get("item_equipment_slot"), "name": i.get("item_name"), "starforce": i.get("starforce"),
                   "set": "럭키" if set_of(i.get("item_name", ""))[1] else set_of(i.get("item_name", ""))[0],
                   "grade": i.get("potential_option_grade"), "add_grade": i.get("additional_potential_option_grade"),
                   "potentials": [i.get(f"potential_option_{n}") for n in (1, 2, 3) if i.get(f"potential_option_{n}")],
                   "additional": [i.get(f"additional_potential_option_{n}") for n in (1, 2, 3)
                                  if i.get(f"additional_potential_option_{n}")],
                   "icon": i.get("item_icon")}
                  for i in ch["items"]],
        "set_counts": _set_counts(ch["items"]),
        "hexa_cores": ch["hexa_cores"], "source": ch["source"], "date": ch["date"], "note": ch["note"],
        "attribution": "Data based on NEXON Open API",
        "hexa_hwansan_saved": anchors.current(ch, CONTEXT["anchor_session"], dl.curve()),
        "boss_presets": ch["boss_presets"],
    }


VERDICT_LABELS = np.array(["불가", "최소컷", "가능", "여유"])


def _verdict(ratio, tiers: list):
    v = VERDICT_LABELS[np.searchsorted(np.asarray(tiers, dtype=float), np.asarray(ratio, dtype=float), side="right")]
    return str(v) if np.ndim(v) == 0 else v


def _select_bosses(mode=None, bosses=None) -> pd.DataFrame:
    b = dl.bosses()
    if bosses:
        sel = b[b["라벨"].isin(bosses)].drop_duplicates("라벨")
        missing = sorted(set(bosses) - set(sel["라벨"]))
        if missing:
            raise ValueError(f"등록되지 않은 보스: {missing} (형식: '하드 선택받은 세렌', 목록은 보스 기준표 탭)")
        return sel
    if mode is not None:
        return b[b["모드"] == int(mode)]
    raise ValueError("mode 또는 bosses가 필요합니다")


def _need(h100, party, rel, pct):
    c = dl.curve()
    return c.inv(c.lnG(h100) + math.log(pct / 100 / (party * rel)))


def _member_ratio(m: dict, r, gap: int, arc_ref: int) -> float:
    rel = 1.0
    if m.get("name") and r["포스종류"] in ("아케인", "어센틱") and not pd.isna(r["요구포스"]):
        try:
            mc = _char(m["name"])
            have = mc["arcane_force"] if r["포스종류"] == "아케인" else mc["authentic_force"]
            rel = calc.force_rel(r["포스종류"], int(have), int(r["요구포스"]), gap, arc_ref)
        except Exception:
            rel = 1.0
    return dl.curve().ratio(float(m["hexa_hwansan"]), r["H100"]) * rel * 100


def check_boss_cut(hexa_hwansan: float, tiers: list, force_bonus: list, party: int = 1, mode: int | None = None,
                   bosses: list | None = None, name: str | None = None, arcane_force: int | None = None,
                   authentic_force: int | None = None, party_members: list | None = None) -> dict:
    sel = _select_bosses(mode, bosses)
    members = party_members or []
    if members:
        party = 1 + len(members)
    if name:
        ch = _char(name)
        arcane_force = ch["arcane_force"] if arcane_force is None else arcane_force
        authentic_force = ch["authentic_force"] if authentic_force is None else authentic_force
    gap, arc_ref = int(force_bonus[0]), int(force_bonus[1])
    c = dl.curve()
    base = c.ratio(float(hexa_hwansan), sel["H100"].to_numpy(dtype=float)) * 100
    out = []
    for (_, r), mine0 in zip(sel.iterrows(), np.atleast_1d(base)):
        row = {"boss": r["라벨"], "party": party, "H100": int(r["H100"]), "force_type": r["포스종류"],
               "force_need": None if pd.isna(r["요구포스"]) else int(r["요구포스"]), "samples": int(r["표본수"])}
        if party > r["최대인원"]:
            row.update(verdict="인원 초과", note=f"최대 {r['최대인원']}인")
            out.append(row)
            continue
        have = {"아케인": arcane_force, "어센틱": authentic_force}.get(r["포스종류"])
        rel = 1.0
        if row["force_need"] and have is not None:
            rel = calc.force_rel(r["포스종류"], int(have), row["force_need"], gap, arc_ref)
            row.update(force_have=int(have), force_rel=round(rel, 3))
        elif row["force_need"]:
            row["note"] = "포스 정보 없음 → 최대 포스 가정"
        others = sum(_member_ratio(m, r, gap, arc_ref) for m in members)
        mine = float(mine0) * rel
        ratio = mine + others if members else party * mine
        row["ratio"] = round(ratio, 1)
        if members:
            row.update(my_ratio=round(mine, 1), members_ratio=round(others, 1))
        if have is not None and row["force_need"] and have < row["force_need"]:
            row.update(verdict="포스 부족", force_short=row["force_need"] - int(have))
        else:
            row["verdict"] = _verdict(ratio, tiers)
        if members:
            row.update({k: (round(_need(r["H100"], 1, rel, t - others)) if t > others else 0)
                        for k, t in zip(("need_min", "need_ok", "need_easy"), tiers)})
        else:
            row.update(need_min=round(_need(r["H100"], party, rel, tiers[0])),
                       need_ok=round(_need(r["H100"], party, rel, tiers[1])),
                       need_easy=round(_need(r["H100"], party, rel, tiers[2])))
        out.append(row)
    return {"hexa_hwansan": hexa_hwansan, "tiers": tiers, "results": out, "data_notes": dl.data_notes()}


def _set_bonus(items: list[dict]) -> dict:
    cnt, lucky = {}, False
    for it in items:
        s, lk = set_of(it.get("item_name", ""))
        if lk:
            lucky = True
        elif s:
            cnt[s] = cnt.get(s, 0) + 1
    eff = dl.set_effects()
    tot = calc.empty()
    for s, n in cnt.items():
        n = n + 1 if lucky and n >= 3 else n
        for k in range(2, n + 1):
            if (s, k) in eff:
                tot = calc.add(tot, eff[(s, k)])
    return tot


def _same_item(a: str, b: str) -> bool:
    a, b = a.replace("여명의 ", "").strip(), b.replace("여명의 ", "").strip()
    return bool(a) and bool(b) and (a in b or b in a)


def _set_counts(items: list[dict]) -> dict:
    cnt = {}
    for it in items:
        s, lucky = set_of(it.get("item_name", ""))
        if s and not lucky:
            cnt[s] = cnt.get(s, 0) + 1
    return cnt


def _swap_eval(ch, p, items, cand, hh, boss_def):
    slots = SLOT_GROUPS.get(cand["slot"], [cand["slot"]])
    base_set = _set_bonus(items)
    best = None
    for slot in slots:
        cur = next((i for i in items if i.get("item_equipment_slot") == slot), None)
        cur_name = cur.get("item_name", "") if cur else ""
        if cur_name in calc.NO_SWAP:
            continue
        if any(_same_item(cand["item_name"], i.get("item_name", "")) for i in items
               if i.get("item_equipment_slot") != slot and i.get("item_equipment_slot") in slots):
            continue
        new_items = [i for i in items if i.get("item_equipment_slot") != slot] + [
            {"item_equipment_slot": slot, "item_name": cand["item_name"], "_opts": cand["_opts"]}]
        if sum(1 for i in new_items if set_of(i.get("item_name", ""))[0] == "여명의 보스") == 3:
            continue
        old_o = cur.get("_opts") if cur and "_opts" in cur else (
            calc.item_options(cur, ch["main"], ch["level"]) if cur else calc.empty())
        delta = calc.swap_delta(old_o, cand["_opts"])
        sb = calc.swap_delta(base_set, _set_bonus(new_items))
        for k in calc.STAT_KEYS:
            if k != "ied":
                delta[k] += sb[k]
        if sb["ied"]:
            delta["ied"] = (1 - (1 - delta["ied"] / 100) * (1 - sb["ied"] / 100)) * 100 if delta["ied"] >= 0 and sb["ied"] >= 0 else delta["ied"] + sb["ied"]
        r = calc.ratio(p, delta, boss_def)
        new_hh = dl.curve().scale(hh, r)
        if best is None or new_hh - hh > best["gain"]:
            best = {"slot": slot, "current": cur_name or "(없음)", "gain": new_hh - hh, "ratio": r, "delta": delta,
                    "new_items": new_items}
    return best


def _candidates(ch: dict, tariff: bool) -> list[dict]:
    out = []
    for _, r in dl.listings_for(ch["group"]).iterrows():
        d = r.to_dict()
        d["_opts"] = calc.listing_options(r, ch["main"])
        d["cost"] = r["price_eok"] * (1.1 if tariff else 1.0)
        out.append(d)
    return out


def find_upgrades(name: str, hexa_hwansan: float, top_n: int = 10, budget: float | None = None,
                  boss_force: str = "어센틱") -> dict:
    ch = _char(name)
    p = _profile(ch)
    boss_def = 3.0 if boss_force == "아케인" else 3.8
    rows = []
    for c in _candidates(ch, CONTEXT.get("tariff", False)):
        if budget is not None and c["cost"] > budget:
            continue
        ev = _swap_eval(ch, p, ch["items"], c, hexa_hwansan, boss_def)
        if not ev or ev["gain"] <= 0:
            continue
        rows.append({"id": c["id"], "slot": ev["slot"], "current": ev["current"],
                     "icon_current": dl.item_icon(ev["current"]), "icon_new": dl.item_icon(c["item_name"]),
                     "new": f"{c['item_name']} {int(c['starforce'])}성", "cost": round(c["cost"], 2),
                     "cost_krw": dl.krw(c["cost"]),
                     "cost_range": f"{c['cost'] * 0.8:.1f}~{c['cost'] * 1.2:.1f}",
                     "gain": round(ev["gain"]), "eff": round(ev["gain"] / max(c["cost"], 0.01), 1)})
    rows.sort(key=lambda r: (-r["eff"], r["cost"]))
    seen, uniq = set(), []
    for r in rows:
        if (r["slot"], r["new"]) not in seen:
            seen.add((r["slot"], r["new"]))
            uniq.append(r)
    return {"name": ch["name"], "hexa_hwansan": hexa_hwansan, "tariff": CONTEXT.get("tariff", False),
            "count": len(uniq), "results": uniq[:top_n], "unit": "eff = 헥사 환산 상승 ÷ 억 메소",
            "data_notes": dl.data_notes()}


def _core_level(ch: dict, core: str) -> int:
    parts = [x.strip() for x in core.split("/")]
    for c in ch["hexa_cores"]:
        n = (c.get("core") or "").strip()
        if n == core or n in parts or any(n.startswith(x) or x.startswith(n) for x in parts if n):
            return int(c["level"])
    return 0


def _next_hexa(ch: dict, levels: dict) -> list[dict]:
    h = dl.hexa_steps()
    h = h[h["job"] == ch["job"]].sort_values("step_order")
    out, done = [], set()
    for _, r in h.iterrows():
        core = r["core"]
        if core in done:
            continue
        cur = levels.get(core, 0)
        if r["lv_to"] <= cur:
            continue
        done.add(core)
        frac = (r["lv_to"] - cur) / (r["lv_to"] - r["lv_from"]) if r["lv_from"] < cur else 1.0
        out.append({"core": core, "lv_from": max(cur, int(r["lv_from"])), "lv_to": int(r["lv_to"]),
                    "pieces": int(round(r["pieces"] * frac)), "fd_pct": float(r["fd_pct"]) * frac,
                    "step_order": int(r["step_order"])})
    return out


def _levels(ch: dict) -> dict:
    h = dl.hexa_steps()
    return {core: _core_level(ch, core) for core in h[h["job"] == ch["job"]]["core"].unique()}


def compare_hexa(name: str, hexa_hwansan: float, top_n: int = 10) -> dict:
    ch = _char(name)
    levels = _levels(ch)
    if not levels:
        return {"name": ch["name"], "next_steps": [], "note": f"{ch['job']} 헥사 단계표가 없습니다"}
    price = dl.PIECE_PRICE_EOK
    rows = []
    for s in _next_hexa(ch, levels):
        new_hh = dl.curve().scale(hexa_hwansan, 1 + s["fd_pct"] / 100)
        cost = s["pieces"] * price
        rows.append({"core": s["core"], "level": f"{s['lv_from']}→{s['lv_to']}", "pieces": s["pieces"],
                     "cost": round(cost, 2), "cost_krw": dl.krw(cost), "gain": round(new_hh - hexa_hwansan),
                     "eff": round((new_hh - hexa_hwansan) / max(cost, 0.01), 1)})
    rows.sort(key=lambda r: -r["eff"])
    return {"name": ch["name"], "piece_price_eok": price, "core_levels": levels, "next_steps": rows[:top_n],
            "note": "이미 쓴 조각은 제외하고 앞으로 드는 비용만 계산 (docs/02 §2.6)", "data_notes": dl.data_notes()}


SET_PATTERNS = {
    "자유": lambda before, after: True,
    "여명 유지": lambda before, after: after.get("여명의 보스", 0) == before.get("여명의 보스", 0),
    "칠흑 우선": lambda before, after: after.get("여명의 보스", 0) <= before.get("여명의 보스", 0),
}


def _greedy(ch, hh0, target, budget, use_equip, use_hexa, boss_def, tariff, pattern="자유", hexa_cap=None):
    p = _profile(ch)
    items = list(ch["items"])
    hh, spent, picks = hh0, 0.0, []
    cands = _candidates(ch, tariff) if use_equip else []
    used_slots = set()
    levels = _levels(ch) if use_hexa else {}
    price = dl.PIECE_PRICE_EOK
    equip_n = hexa_n = pieces_used = 0
    while hh < target and equip_n < 30 and hexa_n < 300:
        left = None if budget is None else budget - spent
        options = []
        for c in cands:
            if left is not None and c["cost"] > left:
                continue
            ev = _swap_eval(ch, p, items, c, hh, boss_def)
            if ev and ev["gain"] > 0 and ev["slot"] not in used_slots \
                    and SET_PATTERNS[pattern](_set_counts(ch["items"]), _set_counts(ev["new_items"])):
                options.append(("equip", ev["gain"] / max(c["cost"], 0.01), c, ev))
        for s in (_next_hexa(ch, levels) if use_hexa else []):
            cost = s["pieces"] * price
            if left is not None and cost > left:
                continue
            if hexa_cap is not None and pieces_used + s["pieces"] > hexa_cap:
                continue
            new_hh = dl.curve().scale(hh, 1 + s["fd_pct"] / 100)
            options.append(("hexa", (new_hh - hh) / max(cost, 0.01), s, new_hh))
        if not options:
            break
        kind, eff, obj, ev = options[int(np.argmax([o[1] for o in options]))]
        if kind == "equip":
            hh += ev["gain"]
            p = calc.apply(p, ev["delta"])
            items = ev["new_items"]
            spent += obj["cost"]
            used_slots.add(ev["slot"])
            equip_n += 1
            picks.append({"type": "장비", "what": f"{ev['slot']}: {ev['current']} → {obj['item_name']} {int(obj['starforce'])}성",
                          "cost": round(obj["cost"], 2), "cost_krw": dl.krw(obj["cost"]), "hwansan_after": round(hh),
                          "icon_current": dl.item_icon(ev["current"]), "icon_new": dl.item_icon(obj["item_name"]),
                          "id": obj["id"], "slot": ev["slot"], "world": obj.get("world"),
                          "scissors": obj.get("scissors"), "price": round(obj["price_eok"], 2)})
        else:
            cost = obj["pieces"] * price
            hh = ev
            spent += cost
            levels[obj["core"]] = obj["lv_to"]
            hexa_n += 1
            pieces_used += obj["pieces"]
            picks.append({"type": "헥사", "what": f"{obj['core']} {obj['lv_from']}→{obj['lv_to']}",
                          "cost": round(cost, 2), "cost_krw": dl.krw(cost), "hwansan_after": round(hh),
                          "pieces": obj["pieces"],
                          "fd_pct": obj["fd_pct"]})
    return {"reached": bool(hh >= target), "final_hwansan": round(hh), "total_cost": round(spent, 2),
            "total_cost_krw": dl.krw(spent),
            "shortfall": max(0, round(target - hh)), "steps": _merge_hexa(picks)}


def _merge_hexa(picks):
    out = []
    for s in picks:
        if out and s["type"] == "헥사" and out[-1]["type"] == "헥사" and out[-1]["what"].split(" ")[0] == s["what"].split(" ")[0] \
                and out[-1]["what"].rsplit(" ", 1)[0] == s["what"].rsplit(" ", 1)[0]:
            a = out[-1]["what"].rsplit(" ", 1)
            out[-1] = {"type": "헥사", "what": a[0] + " " + a[1].split("→")[0] + "→" + s["what"].rsplit("→", 1)[1],
                       "cost": round(out[-1]["cost"] + s["cost"], 2),
                       "cost_krw": dl.krw(out[-1]["cost"] + s["cost"]), "hwansan_after": s["hwansan_after"],
                       "pieces": out[-1].get("pieces", 0) + s.get("pieces", 0),
                       "fd_pct": ((1 + out[-1]["fd_pct"] / 100) * (1 + s["fd_pct"] / 100) - 1) * 100}
        else:
            out.append(s)
    return out


def evaluate_steps(name: str, hexa_hwansan: float, steps: list[dict], boss_force: str = "어센틱") -> dict:
    ch = _char(name)
    p = _profile(ch)
    items = list(ch["items"])
    hh, cost = float(hexa_hwansan), 0.0
    by_id = {c["id"]: c for c in _candidates(ch, False)}
    boss_def = 3.0 if boss_force == "아케인" else 3.8
    for s in steps:
        if s["type"] == "장비":
            c = dict(by_id[s["id"]])
            c["slot"] = s["slot"]
            ev = _swap_eval(ch, p, items, c, hh, boss_def)
            if not ev:
                continue
            hh += ev["gain"]
            p = calc.apply(p, ev["delta"])
            items = ev["new_items"]
        else:
            hh = dl.curve().scale(hh, 1 + s["fd_pct"] / 100)
        cost += s["cost"]
    return {"hexa_hwansan": round(hh), "cost": round(cost, 2), "cost_krw": dl.krw(cost)}


def _target_from_boss(name, boss_label, party, target_pct, force_bonus, members=None):
    b = dl.bosses()
    r = b[b["라벨"] == boss_label]
    if r.empty:
        raise ValueError(f"등록되지 않은 보스: {boss_label}")
    r = r.iloc[0]
    size = 1 + len(members) if members else party
    if size > r["최대인원"]:
        raise ValueError(f"{boss_label}은(는) 최대 {r['최대인원']}인입니다 ({size}인 요청)")
    rel = 1.0
    if name and r["포스종류"] in ("아케인", "어센틱") and not pd.isna(r["요구포스"]):
        ch = _char(name)
        have = ch["arcane_force"] if r["포스종류"] == "아케인" else ch["authentic_force"]
        if have < r["요구포스"]:
            raise ValueError(f"포스 부족: {boss_label} 요구 {int(r['요구포스'])}, 보유 {have}. 심볼부터 올려야 합니다")
        gap, ref = force_bonus or [50, 1350]
        rel = calc.force_rel(r["포스종류"], int(have), int(r["요구포스"]), int(gap), int(ref))
    if members:
        gap, ref = force_bonus or [50, 1350]
        others = sum(_member_ratio(m, r, int(gap), int(ref)) for m in members)
        if others >= target_pct:
            return 0.0
        return _need(r["H100"], 1, rel, target_pct - others)
    return _need(r["H100"], party, rel, target_pct)


def plan_budget(name: str, hexa_hwansan: float, target_hwansan: float | None = None, boss: str | None = None,
                party: int = 1, target_pct: float | None = None, budget: float | None = None,
                strategy: str = "전부", force_bonus: list | None = None, boss_force: str = "어센틱",
                party_members: list | None = None, set_pattern: str = "자유") -> dict:
    ch = _char(name)
    if set_pattern not in SET_PATTERNS:
        raise ValueError(f"set_pattern은 {list(SET_PATTERNS)} 중 하나")
    if target_hwansan is None:
        if not boss or target_pct is None:
            raise ValueError("target_hwansan 또는 (boss, target_pct)가 필요합니다")
        target_hwansan = _target_from_boss(name, boss, party, target_pct, force_bonus, party_members)
    target_hwansan = float(target_hwansan)
    tariff = CONTEXT.get("tariff", False)
    boss_def = 3.0 if boss_force == "아케인" else 3.8
    modes = {"장비만": (True, False), "헥사만": (False, True), "혼합": (True, True)}
    if strategy != "전부":
        modes = {strategy: modes[strategy]}
    if hexa_hwansan >= target_hwansan:
        return {"name": ch["name"], "target_hwansan": round(target_hwansan), "already": True, "best": None, "plans": {}}
    cap = CONTEXT.get("hexa_cap")
    plans = {k: _greedy(ch, hexa_hwansan, target_hwansan, budget, e, h, boss_def, tariff, set_pattern, cap)
             for k, (e, h) in modes.items()}
    reached = {k: v for k, v in plans.items() if v["reached"]}
    best = min(reached, key=lambda k: reached[k]["total_cost"]) if reached else None
    return {"name": ch["name"], "hexa_hwansan": hexa_hwansan, "target_hwansan": round(target_hwansan),
            "budget": budget, "tariff": tariff, "best": best, "plans": plans, "set_pattern": set_pattern,
            "hexa_cap": cap,
            "note": "가격은 수집 최저가 기준, 실제 구매가는 ±20% 차이 가능 (docs/03 §3.3). "
                    f"현금은 1억 메소 = {dl.KRW_PER_EOK:,}원으로 환산 (docs/03 §3.8)", "data_notes": dl.data_notes()}


def draw_chart(type: str, hexa_hwansan: float | None = None, name: str | None = None, mode: int | None = None,
               bosses: list | None = None, party: int = 1, tiers: list | None = None, force_bonus: list | None = None,
               target_hwansan: float | None = None, boss: str | None = None, target_pct: float | None = None,
               budget: float | None = None) -> dict:
    cid = f"chart{next(_chart_seq)}"
    if type == "boss_ratio":
        res = check_boss_cut(hexa_hwansan, tiers or [90, 110, 200], force_bonus or [50, 1350], party, mode, bosses, name)
        df = pd.DataFrame([r for r in res["results"] if "ratio" in r])[["boss", "ratio", "verdict"]]
        CHARTS[cid] = {"type": type, "data": df, "tiers": res["tiers"], "party": party}
        caption = f"보스별 배율 ({party}인, 헥사 환산 {hexa_hwansan:,.0f})"
    elif type == "upgrade_eff":
        res = find_upgrades(name, hexa_hwansan, top_n=12, budget=budget)
        df = pd.DataFrame(res["results"])
        if not df.empty:
            df["label"] = df["slot"] + " " + df["new"]
        hx = compare_hexa(name, hexa_hwansan)
        if hx.get("next_steps"):
            h = pd.DataFrame(hx["next_steps"])
            h["label"] = "헥사 " + h["core"].str.split("/").str[0] + " " + h["level"]
            h["slot"] = "헥사"
            df = pd.concat([df, h[["label", "slot", "eff", "cost", "gain"]]], ignore_index=True)
        CHARTS[cid] = {"type": type, "data": df}
        caption = "교체·강화 후보 효율 (헥사 환산 ÷ 억 메소)"
    elif type == "plan_curve":
        res = plan_budget(name, hexa_hwansan, target_hwansan, boss, party, target_pct, budget, "전부", force_bonus)
        rows = []
        for k, pl in res.get("plans", {}).items():
            cost = 0.0
            rows.append({"전략": k, "누적비용": 0.0, "헥사환산": hexa_hwansan})
            for s in pl["steps"]:
                cost += s["cost"]
                rows.append({"전략": k, "누적비용": round(cost, 2), "헥사환산": s["hwansan_after"]})
        CHARTS[cid] = {"type": type, "data": pd.DataFrame(rows), "target": res["target_hwansan"]}
        caption = f"전략별 비용 대비 환산 (목표 {res['target_hwansan']:,})"
    else:
        raise ValueError("type은 boss_ratio, upgrade_eff, plan_curve 중 하나")
    return {"chart_id": cid, "caption": caption}
