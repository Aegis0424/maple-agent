from functools import lru_cache
from pathlib import Path

import pandas as pd

import calc

DATA = Path(__file__).parent / "data"
GROUP_ALIAS = {"마법사": "법사"}
PIECE_PRICE_EOK = 0.0645
KRW_PER_EOK = 1400


def krw(eok: float) -> int:
    return int(round(float(eok) * KRW_PER_EOK))


REMOTE = {"repo": None, "token": None}


def _fetch_private(name: str) -> Path:
    import base64
    import json
    import urllib.request
    url = f"https://api.github.com/repos/{REMOTE['repo']}/contents/{name}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {REMOTE['token']}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        body = json.loads(r.read().decode("utf-8"))
    if body.get("content"):
        data = base64.b64decode(body["content"])
    else:
        with urllib.request.urlopen(urllib.request.Request(body["download_url"], headers={
                "Authorization": f"Bearer {REMOTE['token']}"}), timeout=60) as r:
            data = r.read()
    DATA.mkdir(exist_ok=True)
    (DATA / name).write_bytes(data)
    return DATA / name


def _path(name: str) -> Path:
    p = DATA / name
    if not p.exists() and REMOTE["repo"] and REMOTE["token"]:
        return _fetch_private(name)
    if not p.exists():
        raise FileNotFoundError(f"data/{name}이(가) 없습니다. 비공개 데이터 저장소 설정(DATA_REPO, GITHUB_TOKEN)을 확인하세요.")
    return p


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(_path(name), encoding="utf-8-sig")


@lru_cache(maxsize=1)
def bosses() -> pd.DataFrame:
    b = _read("boss_cuts.csv")
    b["요구포스"] = pd.to_numeric(b["요구포스"], errors="coerce")
    b["H100"] = pd.to_numeric(b["H100"], errors="coerce")
    b["최대인원"] = pd.to_numeric(b["최대인원"], errors="coerce").fillna(6).astype(int)
    b["포스종류"] = b["포스종류"].fillna("없음")
    b["라벨"] = b["난이도"] + " " + b["보스"]
    b["방어계수"] = pd.to_numeric(b["방어율"], errors="coerce").fillna(380) / 100
    return b


@lru_cache(maxsize=1)
def curve() -> calc.HwCurve:
    return calc.HwCurve(_path("hw_curve.csv"))


@lru_cache(maxsize=1)
def listings() -> pd.DataFrame:
    m = _read("listings.csv")
    m["price_eok"] = m["price"] / 1e8
    m["id"] = [f"L{i:03d}" for i in range(1, len(m) + 1)]
    return m


def listings_for(group: str) -> pd.DataFrame:
    m = listings()
    return m[m["job_group"] == GROUP_ALIAS.get(group, group)]


@lru_cache(maxsize=1)
def hexa_steps() -> pd.DataFrame:
    return _read("hexa_steps.csv")


@lru_cache(maxsize=1)
def set_effects() -> dict:
    t = _read("set_effects.csv")
    return {(r["세트"], int(r["세트수"])): calc.set_row_options(r) for _, r in t.iterrows()}


@lru_cache(maxsize=1)
def set_keywords() -> list[tuple[str, str, bool]]:
    t = _read("set_keywords.csv")
    return [(r["키워드"], r["세트"], str(r["럭키"]).upper() == "TRUE") for _, r in t.iterrows()]


ICONS: dict[str, str] = {}


def icons_from_raw(raw: dict) -> dict:
    out = {}
    item = raw.get("item", {}) or {}
    for k in ("item_equipment", "item_equipment_preset_1", "item_equipment_preset_2", "item_equipment_preset_3"):
        for i in item.get(k) or []:
            if i.get("item_icon") and i.get("item_name"):
                out[i["item_name"]] = i["item_icon"]
    return out


@lru_cache(maxsize=1)
def _seed_icons() -> bool:
    import json
    for p in (DATA / "snapshots").glob("*.json"):
        try:
            ICONS.update(icons_from_raw(json.loads(p.read_text(encoding="utf-8"))))
        except Exception:
            pass
    return True


def item_icon(name: str) -> str | None:
    _seed_icons()
    return ICONS.get(name)




def data_notes() -> list[str]:
    b = bosses()
    notes = []
    est = b[b["포스확인"] == "추정"]
    if len(est):
        notes.append(f"요구 포스 {len(est)}건은 추정값")
    few = b[b["표본수"] < 5]
    if len(few):
        notes.append("표본 5건 미만 보스: " + ", ".join(few["라벨"]))
    notes.append("시세 수집일 " + str(listings()["collected_week"].max()))
    return notes
