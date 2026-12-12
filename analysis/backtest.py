"""판정 검증.

1) 메이플스카우터 보스컷 표본(data/boss_cut_samples.csv)으로 사람 단위 교차검증을 한다.
   한 사람을 빼고 나머지 표본으로 보스별 H100을 다시 구한 뒤, 뺀 사람의 배율과 판정을 예측해 스카우터 값과 비교한다.
2) data/clear_records.csv(직접 모은 실제 클리어 기록)가 있으면 판정과 실제 클리어 여부를 비교한다.

python analysis/backtest.py
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import data_loader as dl  # noqa: E402

TIERS = [90, 110, 200]
LABELS = ["불가", "최소컷", "가능", "여유"]
OUT = ROOT / "analysis"


def verdict(r: np.ndarray) -> np.ndarray:
    return np.array(LABELS)[np.searchsorted(TIERS, r, side="right")]


def cross_validate(s: pd.DataFrame) -> pd.DataFrame:
    c = dl.curve()
    s = s[(s["hexa_hwansan"] > 0) & (s["scouter_ratio"] > 0)].copy()
    s["lnG"] = s["hexa_hwansan"].map(c.lnG)
    s["implied"] = s["lnG"] - np.log(s["scouter_ratio"] / 100)
    rows = []
    for (boss, person), g in s.groupby(["boss", "person"]):
        rest = s[(s["boss"] == boss) & (s["person"] != person)]
        if rest.empty:
            continue
        lng100 = rest["implied"].mean()
        pred = 100 * np.exp(g["lnG"].to_numpy() - lng100)
        for (_, r), p in zip(g.iterrows(), pred):
            rows.append({"person": person, "boss": boss, "hexa_hwansan": r["hexa_hwansan"],
                         "scouter_ratio": r["scouter_ratio"], "pred_ratio": round(p, 1),
                         "h100_cv": round(c.inv(lng100)), "train_samples": len(rest)})
    out = pd.DataFrame(rows)
    out["abs_err_pct"] = (np.abs(out["pred_ratio"] / out["scouter_ratio"] - 1) * 100).round(2)
    out["scouter_verdict"] = verdict(out["scouter_ratio"].to_numpy())
    out["pred_verdict"] = verdict(out["pred_ratio"].to_numpy())
    out["agree"] = out["scouter_verdict"] == out["pred_verdict"]
    return out


def clear_records(path: Path) -> dict | None:
    if not path.exists():
        return None
    rec = pd.read_csv(path, encoding="utf-8-sig")
    b = dl.bosses().drop_duplicates("라벨").set_index("라벨")
    c = dl.curve()
    rec = rec[rec["boss"].isin(b.index)].copy()
    rec["ratio"] = [p * c.ratio(h, b.loc[x, "H100"]) * 100 for x, h, p in zip(rec["boss"], rec["hexa_hwansan"], rec["party"])]
    rec["판정"] = verdict(rec["ratio"].to_numpy())
    rec["예측클리어"] = rec["ratio"] >= TIERS[0]
    rec["실제클리어"] = rec["cleared"].astype(str).str.upper().isin(["Y", "O", "TRUE", "1"])
    rec["일치"] = rec["예측클리어"] == rec["실제클리어"]
    rec.to_csv(OUT / "clear_records_result.csv", index=False, encoding="utf-8-sig")
    return {"records": int(len(rec)), "agree_pct": round(float(rec["일치"].mean() * 100), 1) if len(rec) else None}


def main():
    s = pd.read_csv(ROOT / "data" / "boss_cut_samples.csv", encoding="utf-8-sig")
    cv = cross_validate(s)
    cv.to_csv(OUT / "backtest_result.csv", index=False, encoding="utf-8-sig")
    conf = pd.crosstab(cv["scouter_verdict"], cv["pred_verdict"]).reindex(index=LABELS, columns=LABELS, fill_value=0)
    summary = {
        "method": "사람 단위 교차검증: 한 사람의 표본을 빼고 나머지로 보스별 H100을 구한 뒤 그 사람의 배율을 예측해 "
                  "스카우터 배율과 비교 (판정 구간 90/110/200%)",
        "samples": int(len(cv)), "people": int(cv["person"].nunique()), "bosses": int(cv["boss"].nunique()),
        "verdict_agree_pct": round(float(cv["agree"].mean() * 100), 1),
        "median_abs_err_pct": round(float(cv["abs_err_pct"].median()), 2),
        "p90_abs_err_pct": round(float(cv["abs_err_pct"].quantile(0.9)), 2),
        "off_by_two_or_more": int((np.abs(cv["scouter_verdict"].map(LABELS.index) - cv["pred_verdict"].map(LABELS.index)) >= 2).sum()),
        "confusion": conf.to_dict(),
        "clear_records": clear_records(ROOT / "data" / "clear_records.csv"),
    }
    (OUT / "backtest_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"표본 {summary['samples']}건 · {summary['people']}명 · 보스 {summary['bosses']}종")
    print(f"판정 일치 {summary['verdict_agree_pct']}% · 배율 오차 중앙값 {summary['median_abs_err_pct']}% · "
          f"90분위 {summary['p90_abs_err_pct']}% · 두 구간 이상 어긋남 {summary['off_by_two_or_more']}건")
    print(conf)
    worst = cv.groupby("boss")["agree"].mean().sort_values().head(5)
    print("일치율 낮은 보스:", ", ".join(f"{k} {v * 100:.0f}%" for k, v in worst.items()))
    if summary["clear_records"]:
        print("실제 클리어 기록:", summary["clear_records"])


if __name__ == "__main__":
    main()
