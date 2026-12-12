import pytest

import character
import tools
from agent import run_agent
from conftest import BONUS, TIERS, FakeLLM

NAME = "얼왕문도"
S = {"name": NAME, "hexa_hwansan": 101000, "prefer_snapshot": True}


@pytest.fixture(autouse=True)
def frozen_snapshot(monkeypatch):
    from pathlib import Path
    monkeypatch.setattr(character, "SNAP_DIR", Path(__file__).parent / "fixtures" / "snapshots")
    character.clear_cache()
    tools._setups.clear()
    yield
    character.clear_cache()
    tools._setups.clear()


def search(q):
    return {"thought": "", "action": "search_guide", "args": {"query": q}}


def final(**kw):
    ans = {"summary": "요약", "boss_verdicts": [], "recommendations": [], "numbers": [], "sources": [], "limits": ""}
    ans.update(kw)
    return {"thought": "", "action": "final", "answer": ans}


def cut(**kw):
    a = {"hexa_hwansan": 101000, "tiers": TIERS, "force_bonus": BONUS, "name": NAME}
    a.update(kw)
    return {"thought": "", "action": "check_boss_cut", "args": a}


def plan(**kw):
    a = {"name": NAME, "hexa_hwansan": 101000, "force_bonus": BONUS}
    a.update(kw)
    return {"thought": "", "action": "plan_budget", "args": a}


def test_s1_normal(index):
    out = run_agent("데카링 솔플 갈 수 있어?", FakeLLM([search("배율 판정 구간"), cut(bosses=["데스티니 카링"]),
                    final(boss_verdicts=[{"boss": "데스티니 카링", "verdict": "최소컷"}],
                          numbers=[{"label": "배율", "value": 104.4, "from_step": 2},
                                   {"label": "가능까지", "value": 102683, "from_step": 2}],
                          sources=[{"doc": "01_boss_cut_criteria.md", "section": "1.3"}])]), S, index)
    r = out["steps"][1]["detail"]["results"][0]
    assert (r["ratio"], r["verdict"], r["need_ok"]) == (104.4, "최소컷", 102683)
    assert all(c["결과"] for c in out["checks"])


def test_s2_budget_plan(index):
    out = run_agent("데카링 가능까지 300억", FakeLLM([search("추천 순서 판정 구간"),
                    plan(boss="데스티니 카링", target_pct=110, budget=300), final()]), S, index)
    d = out["steps"][1]["detail"]
    costs = {k: v["total_cost"] for k, v in d["plans"].items()}
    assert d["best"] == "혼합" and costs == {"장비만": 292.16, "헥사만": 202.34, "혼합": 178.17}
    assert d["plans"]["혼합"]["total_cost_krw"] == 249439
    assert all(abs(st["cost_krw"] - st["cost"] * 1400) <= 14 for st in d["plans"]["혼합"]["steps"])
    text = " ".join(s["what"] for p in d["plans"].values() for s in p["steps"])
    assert "리스트레인트" not in text and "컨티뉴어스" not in text


def test_s3_party_members(index):
    out = run_agent("하카 3인", FakeLLM([search("파티 인원 배율"),
                    cut(bosses=["하드 카링"], party_members=[{"hexa_hwansan": 95000}, {"hexa_hwansan": 80000}]),
                    final()]), S, index)
    r = out["steps"][1]["detail"]["results"][0]
    assert (r["my_ratio"], r["members_ratio"], r["ratio"], r["verdict"]) == (87.0, 121.0, 208.1, "여유")


def test_s4_unreachable(index):
    out = run_agent("익카 솔플 50억", FakeLLM([search("추천 순서"), plan(boss="익스트림 카링", target_pct=110, budget=50),
                    final()]), S, index)
    d = out["steps"][1]["detail"]
    assert d["target_hwansan"] == 204446 and d["best"] is None
    assert d["plans"]["혼합"]["final_hwansan"] == 101493


def test_s5_force_short(index):
    out = run_agent("노멀 발드릭스", FakeLLM([search("포스 부족"), cut(bosses=["노멀 발드릭스"]), final()]), S, index)
    r = out["steps"][1]["detail"]["results"][0]
    assert r["verdict"] == "포스 부족" and r["force_short"] == 110


def test_s6_long_plan_fits_observation(index):
    import harness
    out = run_agent("익카 솔플", FakeLLM([search("추천 순서"), plan(boss="익스트림 카링", target_pct=110), final()]), S, index)
    d = out["steps"][1]["detail"]
    text = harness.wrap_observation(d)
    assert len(d["plans"]["혼합"]["steps"]) > 12 and "생략)" not in text
    assert str(d["plans"]["혼합"]["final_hwansan"]) in text and "steps_omitted" in text
