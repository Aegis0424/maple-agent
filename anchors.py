import json
from datetime import date
from pathlib import Path

import calc

FILE = Path(__file__).parent / "data" / "anchors.json"


def _file() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _write(data: dict):
    FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def find(name: str, session: dict) -> dict | None:
    return session.get(name) or _file().get(name)


def save(ch: dict, site_hwansan: float, session: dict, persist: bool) -> dict:
    rec = {"site_hwansan": float(site_hwansan), "damage_ref": calc.damage(ch["profile"]),
           "preset": ch["preset"], "saved": date.today().isoformat()}
    session[ch["name"]] = rec
    if persist:
        data = _file()
        data[ch["name"]] = rec
        _write(data)
    return rec


def delete(name: str, session: dict, persist: bool):
    session.pop(name, None)
    if persist:
        data = _file()
        if data.pop(name, None) is not None:
            _write(data)


def current(ch: dict, session: dict, curve) -> dict | None:
    rec = find(ch["name"], session)
    if not rec or rec.get("damage_ref", 0) <= 0:
        return None
    r = calc.damage(ch["profile"]) / rec["damage_ref"]
    now = curve.scale(rec["site_hwansan"], r) if abs(r - 1) > 1e-9 else rec["site_hwansan"]
    return {"hexa_hwansan": round(now), "site_hwansan": round(rec["site_hwansan"]), "saved": rec["saved"],
            "changed_pct": round((r - 1) * 100, 2)}
