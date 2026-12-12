"""스펙로드(maple-optimizer) 저장소의 데이터로 data/ 파일을 만든다.

python scripts/import_specroad.py <maple-optimizer 경로>

- boss_cuts.csv   : V4(보스·방어율·표본 수) + V5(레벨·요구 포스·최대 인원) + V8(H100, 헥환 곡선 기준)
- hw_curve.csv    : backend/src/main/resources/hexa/hw_curve.csv 그대로
- listings.csv    : V13 매물 (전사 실측 툴팁을 직업별로 변환한 값, detail = 툴팁 JSON)
- hexa_steps.csv  : V9 직업별 헥사 강화 단계표 (메이플스카우터 추천 순서)
- boss_cut_samples.csv : V4 보스컷 표본(닉네임은 P01 같은 번호로 바꿈)
- set_effects.csv, set_keywords.csv : V2
"""
import csv
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data"
DIFF = {"노말": "노멀"}
MODES = {
    1: ["hard_lucid", "normal_seren", "easy_kalos", "easy_adversary", "hard_seren", "easy_kaling", "easy_bellona",
        "hard_blackMage"],
    2: ["normal_kalos", "normal_adversary", "extreme_lotus", "normal_maleficStar", "normal_kaling", "normal_bellona",
        "chaos_kalos"],
    3: ["extreme_blackMage", "normal_limbo", "normal_bardrix", "extreme_seren", "hard_kaling", "hard_adversary",
        "normal_jupiter"],
    4: ["hard_maleficStar", "hard_limbo", "hard_bellona", "hard_bardrix", "extreme_kalos", "extreme_adversary",
        "extreme_kaling"],
    5: ["destiny_seren", "destiny_kalos", "destiny_kaling", "destiny_adversary", "destiny_limbo", "destiny_bardrix"],
    6: ["normal_maleficStar", "extreme_lotus"],
    7: ["chaos_kalos", "normal_bellona"],
    8: ["extreme_seren", "hard_adversary", "hard_kaling"],
}
MODE_NAME = {1: "입문", 2: "중급", 3: "상위", 4: "최상위", 5: "데스티니", 6: "흉성·익스우 (솔플·2인)",
             7: "카칼·노벨 (2인)", 8: "익세·하대적·하카링 (3인)"}
TUPLE = re.compile(r"\(([^()]*)\)")


def values(sql: str, table: str):
    seg = sql[sql.index(f"INSERT INTO {table}"):]
    seg = seg[seg.index("VALUES") + 6:seg.index(";")]
    for m in TUPLE.finditer(seg):
        yield next(csv.reader([m.group(1)], quotechar="'", skipinitialspace=True))


def main(src: Path):
    mig = src / "backend/src/main/resources/db/migration"
    v4 = (mig / "V4__boss_cut_data.sql").read_text(encoding="utf-8")
    v5 = (mig / "V5__modes_force.sql").read_text(encoding="utf-8")
    v8 = (mig / "V8__hwansan_curve.sql").read_text(encoding="utf-8")
    boss = {}
    for code, name, diff, pdr, h100, n, icon, *_ in values(v4, "boss (boss_code"):
        if code.startswith("champion_"):
            continue
        boss[code] = {"code": code, "보스": name, "난이도": DIFF.get(diff, diff), "방어율": pdr, "표본수": n,
                      "H100": h100, "근거": "V4 값(표본 부족으로 V8 재보정에서 빠짐)"}
    for h, code in re.findall(r"SET h100 = (\d+) WHERE boss_code = '(\w+)'", v8):
        boss[code].update(H100=h, 근거="V8 헥환 곡선 기준")
    block = v5[v5.index("FROM (VALUES"):v5.index(") AS v(")]
    for code, lv, arc, aut, party, ok in re.findall(r"\('(\w+)',\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(\w+)\)", block):
        b = boss[code]
        b.update(레벨=lv, 최대인원=1 if b["난이도"] == "데스티니" else party,
                 포스종류="어센틱" if int(aut) else ("아케인" if int(arc) else "없음"),
                 요구포스=aut if int(aut) else (arc if int(arc) else ""),
                 포스확인="확인" if ok == "TRUE" else "추정")
    boss["extreme_lotus"]["최대인원"] = 2
    rows = []
    for mode, codes in MODES.items():
        for c in codes:
            b = boss[c]
            rows.append([mode, MODE_NAME[mode], b["보스"], b["난이도"], b.get("포스종류", "없음"), b.get("요구포스", ""),
                         b.get("포스확인", ""), b.get("레벨", ""), b.get("최대인원", 6), b["H100"], b["방어율"], b["표본수"],
                         "2026-11-14", "메이플스카우터 보스컷 표본 회귀 · " + b["근거"]])
    with open(OUT / "boss_cuts.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["모드", "모드이름", "보스", "난이도", "포스종류", "요구포스", "포스확인", "레벨", "최대인원", "H100", "방어율",
                    "표본수", "기준시점", "근거"])
        w.writerows(rows)

    shutil.copy(src / "backend/src/main/resources/hexa/hw_curve.csv", OUT / "hw_curve.csv")

    people = {}
    with open(OUT / "boss_cut_samples.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["person", "boss", "status", "hexa_hwansan", "scouter_ratio", "date"])
        for nick, code, status, stat, pct, crawled, _src in values(v4, "boss_cut_sample (nickname"):
            if code not in boss:
                continue
            pid = people.setdefault(nick, f"P{len(people) + 1:02d}")
            b = boss[code]
            w.writerow([pid, f"{b['난이도']} {b['보스']}", status, stat, pct, crawled[:10]])

    lst = mig / "V13__listing_tooltip_detail.sql"
    if not lst.exists():
        lst = mig / "V12__listings_heart_fix.sql"
    v12 = lst.read_text(encoding="utf-8")
    head = re.search(r"INSERT INTO listing \(([^)]*)\)", v12).group(1).split(", ")
    with open(OUT / "listings.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(head)
        for line in v12.splitlines():
            if line.startswith("('"):
                body = line.rstrip(",;")[1:-1].replace("DATE ", "")
                w.writerow(next(csv.reader([body], quotechar="'", skipinitialspace=True)))

    v9 = (mig / "V9__hexa_steps.sql").read_text(encoding="utf-8")
    with open(OUT / "hexa_steps.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["job", "step_order", "core", "lv_from", "lv_to", "erda", "pieces", "fd_pct", "estimated"])
        for line in v9.splitlines():
            if line.startswith("('"):
                row = next(csv.reader([line.rstrip(",;")[1:-1]], quotechar="'", skipinitialspace=True))
                if len(row) == 9:
                    w.writerow(row)

    v2 = (mig / "V2__seed_reference.sql").read_text(encoding="utf-8")
    with open(OUT / "set_effects.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["세트", "세트수", "주스탯", "올스탯", "공마", "보공%", "방무%", "데미지%", "크뎀%"])
        w.writerows(values(v2, "set_effect"))
    with open(OUT / "set_keywords.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["키워드", "세트", "럭키"])
        w.writerows(values(v2, "set_keyword"))
    print("완료:", ", ".join(p.name for p in OUT.glob("*.csv")))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "../maple-optimizer"))
