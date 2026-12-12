import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SNAP_DIR = Path(__file__).parent / "data" / "snapshots"
BASE = "https://open.api.nexon.com/maplestory/v1"
ENDPOINTS = {
    "basic": "/character/basic",
    "stat": "/character/stat",
    "item": "/character/item-equipment",
    "symbol": "/character/symbol-equipment",
    "hexa": "/character/hexamatrix",
    "set": "/character/set-effect",
}
OPTIONAL = {
    "hyper": "/character/hyper-stat",
    "ability": "/character/ability",
    "union": "/user/union-raider",
}
NAME_RE = re.compile(r"^[0-9A-Za-z가-힣]{2,12}$")

JOB_GROUP = {
    "전사": ["히어로", "팔라딘", "다크나이트", "소울마스터", "미하일", "블래스터", "데몬슬레이어", "아란", "카이저",
           "아델", "제로", "렌"],
    "궁수": ["보우마스터", "신궁", "패스파인더", "윈드브레이커", "와일드헌터", "메르세데스", "카인"],
    "마법사": ["아크메이지(불,독)", "아크메이지(썬,콜)", "비숍", "플레임위자드", "배틀메이지", "에반", "루미너스",
            "일리움", "라라", "키네시스"],
    "도적": ["나이트로드", "섀도어", "듀얼블레이더", "나이트워커", "팬텀", "카데나", "칼리", "호영"],
    "해적": ["바이퍼", "캡틴", "캐논마스터", "스트라이커", "메카닉", "엔젤릭버스터", "은월", "아크"],
}
EXCLUDED_JOBS = ("데몬어벤져", "제논")
MAIN_STAT = {"전사": "STR", "궁수": "DEX", "마법사": "INT", "도적": "LUK"}
SUB_STAT = {"STR": "DEX", "DEX": "STR", "INT": "LUK", "LUK": "DEX"}

_cache: dict[str, dict] = {}


class CharacterError(Exception):
    pass


def _get(path: str, params: dict, api_key: str, timeout: float = 8) -> dict:
    if api_key.startswith("sk-ant-"):
        raise CharacterError("NEXON_API_KEY에 Anthropic 키가 들어 있습니다. openapi.nexon.com에서 받은 test_/live_ 키를 넣으세요")
    url = BASE + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"x-nxopen-api-key": api_key, "accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode("utf-8")).get("error", {})
            msg = f"{err.get('name', '')} {err.get('message', '')}".strip()
        except Exception:
            msg = ""
        raise CharacterError(f"넥슨 API {e.code} 오류 ({path}): {msg or e.reason}") from None


def _get_retry(path: str, params: dict, api_key: str) -> dict:
    for attempt in range(3):
        try:
            return _get(path, params, api_key)
        except CharacterError as e:
            if " 429 " not in str(e) or attempt == 2:
                raise
            time.sleep(1.0 + attempt)


def fetch_raw(name: str, api_key: str) -> dict:
    ocid = _get_retry("/id", {"character_name": name}, api_key)["ocid"]
    raw = {"character_name": name}
    for key, path in ENDPOINTS.items():
        time.sleep(0.25)
        raw[key] = _get_retry(path, {"ocid": ocid}, api_key)
    for key, path in OPTIONAL.items():
        time.sleep(0.25)
        try:
            raw[key] = _get_retry(path, {"ocid": ocid}, api_key)
        except CharacterError as e:
            if " 429 " in str(e):
                raise
            raw[key] = None
    return raw


def snapshot_path(name: str) -> Path:
    return SNAP_DIR / f"{name.encode('utf-8').hex()}.json"


def save_snapshot(raw: dict) -> Path:
    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    p = snapshot_path(raw["character_name"])
    p.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def job_group(job: str, main: str) -> str:
    for g, jobs in JOB_GROUP.items():
        if job in jobs:
            if g == "해적" and main == "STR":
                return "해적"
            return g
    return {"STR": "전사", "DEX": "궁수", "INT": "마법사", "LUK": "도적"}.get(main, "기타")


def _stat_map(stat_raw: dict) -> dict:
    out = {}
    for s in stat_raw.get("final_stat", []):
        try:
            out[s["stat_name"]] = float(str(s["stat_value"]).replace(",", ""))
        except (TypeError, ValueError):
            pass
    return out


def _boss_preset(item_raw: dict, stat: dict) -> tuple[int, list[dict]]:
    presets = {i: item_raw.get(f"item_equipment_preset_{i}") for i in (1, 2, 3)}
    presets = {i: v for i, v in presets.items() if v}
    if not presets:
        return 0, item_raw.get("item_equipment", [])
    cur = item_raw.get("preset_no")
    if cur in presets:
        return cur, presets[cur]
    return min(presets), presets[min(presets)]


def parse(raw: dict) -> dict:
    basic = raw["basic"]
    job = basic.get("character_class", "")
    if job in EXCLUDED_JOBS:
        raise CharacterError(f"{job}은(는) 스탯 구조가 달라 지원하지 않습니다 (docs/02 §2.8)")
    level = int(basic.get("character_level", 0))
    st = _stat_map(raw["stat"])
    main = max(("STR", "DEX", "INT", "LUK"), key=lambda k: st.get(k, 0))
    group = job_group(job, main)
    if group in MAIN_STAT:
        main = MAIN_STAT[group]
    sub = SUB_STAT[main]
    preset_no, items = _boss_preset(raw["item"], st)
    presets = {i: raw["item"].get(f"item_equipment_preset_{i}") for i in (1, 2, 3)}
    presets = {i: v for i, v in presets.items() if v}
    symbols = raw.get("symbol", {}).get("symbol", [])
    arcane = sum(int(s.get("symbol_force", 0) or 0) for s in symbols if "아케인" in s.get("symbol_name", ""))
    authentic = sum(int(s.get("symbol_force", 0) or 0) for s in symbols if "어센틱" in s.get("symbol_name", "")
                    or "그랜드" in s.get("symbol_name", ""))
    sym_main = sum(int(str(s.get(f"symbol_{main.lower()}", 0) or 0)) for s in symbols)
    cores = [{"core": c.get("hexa_core_name"), "type": c.get("hexa_core_type"), "level": int(c.get("hexa_core_level", 0))}
             for c in raw.get("hexa", {}).get("character_hexa_core_equipment", []) or []]
    att_name = "마력" if main == "INT" else "공격력"
    final = {
        "main": st.get(main, 0), "sub": st.get(sub, 0), "att": st.get(att_name, 0),
        "dmg": st.get("데미지", 0), "boss": st.get("보스 몬스터 데미지", 0), "ied": st.get("방어율 무시", 0),
        "crit_dmg": st.get("크리티컬 데미지", 0), "final_dmg": st.get("최종 데미지", 0),
    }
    return {
        "name": basic.get("character_name", raw.get("character_name")), "job": job, "group": group,
        "level": level, "main": main, "sub": sub, "final": final, "combat_power": st.get("전투력", 0),
        "arcane_force": int(st.get("아케인포스", arcane) or arcane),
        "authentic_force": int(st.get("어센틱포스", authentic) or authentic),
        "preset": preset_no, "active_preset": preset_no, "presets": presets, "items": items,
        "unaffected_main": sym_main, "hexa_cores": cores,
        "sets": [s.get("set_name") for s in raw.get("set", {}).get("set_effect", []) or []],
        "date": basic.get("date"), "source": raw.get("_source", "api"),
        "world": basic.get("world_name"), "guild": basic.get("character_guild_name"),
        "image": basic.get("character_image"), "exp_rate": basic.get("character_exp_rate"),
        "stat_attack_max": st.get("최대 스탯공격력", 0),
        "raw": {k: raw.get(k) for k in ("basic", "stat", "item", "symbol", "hexa", "set", "hyper", "ability", "union")},
        "hyper": raw.get("hyper"), "ability": raw.get("ability"), "union": raw.get("union"),
    }


def load(name: str, api_key: str | None = None, prefer_snapshot: bool = False) -> dict:
    if not NAME_RE.match(name or ""):
        raise CharacterError("닉네임은 한글·영문·숫자 2~12자입니다")
    if name in _cache:
        return _cache[name]
    raw, note = None, ""
    if api_key and not prefer_snapshot:
        try:
            raw = fetch_raw(name, api_key)
            raw["_source"] = "api"
        except Exception as e:
            note = f"API 조회 실패: {e}"
    if raw is None:
        p = snapshot_path(name)
        if not p.exists():
            why = note if note else "NEXON_API_KEY가 설정되지 않았습니다"
            raise CharacterError(f"{why} / '{name}' 스냅샷도 없습니다")
        raw = json.loads(p.read_text(encoding="utf-8"))
        raw["_source"] = "snapshot"
    ch = parse(raw)
    ch["note"] = note
    import data_loader
    data_loader._seed_icons()
    data_loader.ICONS.update(data_loader.icons_from_raw(raw))
    _cache[name] = ch
    return ch


def clear_cache():
    _cache.clear()
