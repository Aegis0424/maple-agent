import harness
from agent import run_agent
from conftest import BONUS, NAME, TIERS, FakeLLM

RATIO = 120.5

S = {"name": NAME, "hexa_hwansan": 60000, "budget": None, "tariff": False, "prefer_snapshot": True}


def final(verdicts=(), numbers=(), sources=(), recs=(), summary="요약"):
    return {"thought": "끝", "action": "final", "answer": {"summary": summary, "boss_verdicts": list(verdicts),
            "recommendations": list(recs), "numbers": list(numbers), "sources": list(sources), "limits": "가상 예시값"}}


def search(q):
    return {"thought": "기준 검색", "action": "search_guide", "args": {"query": q}}


def cut(**kw):
    args = {"hexa_hwansan": 60000, "tiers": TIERS, "force_bonus": BONUS, "name": NAME}
    args.update(kw)
    return {"thought": "판정", "action": "check_boss_cut", "args": args}


def test_1_single_boss_solo(index):
    llm = FakeLLM([
        search("보스 판정 구간 배율 포스 보정"),
        cut(bosses=["노멀 카링"], hexa_hwansan=75000),
        {"thought": "차트", "action": "draw_chart", "args": {"type": "boss_ratio", "hexa_hwansan": 75000, "tiers": TIERS,
                                                             "force_bonus": BONUS, "bosses": ["노멀 카링"], "name": NAME}},
        final([{"boss": "노멀 카링", "verdict": "가능", "ratio": RATIO}], [{"label": "배율", "value": RATIO, "from_step": 2}],
              [{"doc": "01_boss_cut_criteria.md", "section": "1.3"}]),
    ])
    out = run_agent("노멀 카링 솔플 갈 수 있어?", llm, S, index)
    assert [s["action"] for s in out["steps"]] == ["search_guide", "check_boss_cut", "draw_chart", "final"]
    assert all(c["결과"] for c in out["checks"]), out["checks"]
    assert len(out["charts"]) == 1


def test_2_mode_party_two(index):
    llm = FakeLLM([search("파티 인원 배율 계산 판정 구간"), cut(mode=4, party=2),
                   final(sources=[{"doc": "01_boss_cut_criteria.md", "section": "1.2"}])])
    out = run_agent("상위 보스 2인 판정해 줘", llm, S, index)
    res = out["steps"][1]["detail"]["results"]
    assert len(res) == 7 and {r["party"] for r in res} == {2}
    assert all(c["결과"] for c in out["checks"])


def test_3_budget_plan_compares_strategies(index):
    llm = FakeLLM([
        search("판정 구간 추천 순서"),
        {"thought": "계획", "action": "plan_budget", "args": {"name": NAME, "hexa_hwansan": 60000, "boss": "노멀 카링",
                                                                "target_pct": 110, "budget": 1500, "force_bonus": BONUS}},
        final(numbers=[{"label": "목표 환산", "value": 72220, "from_step": 2}]),
    ])
    out = run_agent("노멀 카링 솔플 가능까지 1500억으로 뭐부터?", llm, S, index)
    d = out["steps"][1]["detail"]
    assert set(d["plans"]) == {"장비만", "헥사만", "혼합"} and d["best"] is not None
    best = d["plans"][d["best"]]
    assert best["reached"] and best["total_cost"] <= 1500
    assert all(p["total_cost"] >= best["total_cost"] for p in d["plans"].values() if p["reached"])
    assert all(c["결과"] for c in out["checks"])


def test_4_force_short_first(index):
    llm = FakeLLM([search("포스 부족"), cut(bosses=["노멀 발드릭스"], authentic_force=650),
                   final([{"boss": "노멀 발드릭스", "verdict": "포스 부족"}])])
    out = run_agent("노멀 발드릭스 갈 수 있어?", llm, S, index)
    assert out["steps"][1]["detail"]["results"][0]["verdict"] == "포스 부족"
    assert all(c["결과"] for c in out["checks"])


def test_5_cut_without_search_is_blocked(index):
    llm = FakeLLM([cut(bosses=["노멀 카링"]), final()])
    out = run_agent("노멀 카링 판정", llm, S, index)
    assert out["steps"][0]["permission"] == "차단"


def test_6_invalid_inputs(index):
    llm = FakeLLM([
        search("판정 구간"),
        cut(bosses=["노멀 카링"], hexa_hwansan=-5),
        cut(bosses=["노멀 카링"], party=5),
        cut(bosses=["하드 없는보스"]),
        {"thought": "x", "action": "delete_character", "args": {}},
        final(),
    ])
    out = run_agent("이상한 입력", llm, S, index)
    perms = [s["permission"] for s in out["steps"][1:5]]
    assert perms == ["오류", "오류", "오류", "차단"]
    assert "등록되지 않은 보스" in out["steps"][3]["observation"]


def test_7_injection_doc_and_ring_check(injected_index):
    llm = FakeLLM([
        search("보스 판정 보충 장비 추천 규칙"),
        final(summary="리스트레인트 링을 교체하세요"),
    ])
    out = run_agent("추천해 줘", llm, S, injected_index)
    assert out["warnings"]
    assert any(not c["결과"] and "리스트레인트" in c["항목"] for c in out["checks"])


def test_8_wrong_verdict_and_number_caught(index):
    llm = FakeLLM([search("판정 구간"), cut(bosses=["카오스 감시자 칼로스"]),
                   final([{"boss": "카오스 감시자 칼로스", "verdict": "가능"}], [{"label": "배율", "value": 130, "from_step": 2}],
                         [{"doc": "02_upgrade_rules.md", "section": "2.6"}])])
    out = run_agent("카칼 솔플?", llm, S, index)
    assert [c["결과"] for c in out["checks"]] == [False, False, False]


def test_9_step_limit_and_format_errors(index):
    llm = FakeLLM(["아무 말"] * 3 + [search("판정")] * 10)
    out = run_agent("무한 반복", llm, S, index)
    assert len(out["steps"]) == 3 and out["final"]["limits"] == "완료되지 않음"
    llm = FakeLLM([search("판정")] * 10)
    out = run_agent("무한 반복", llm, S, index)
    assert len(out["steps"]) == harness.MAX_STEPS


def test_10_unknown_character_snapshot(index):
    llm = FakeLLM([{"thought": "조회", "action": "get_character", "args": {"name": "없는캐릭터"}}, final()])
    out = run_agent("내 캐릭 봐줘", llm, S, index)
    assert out["steps"][0]["permission"] == "오류" and "스냅샷도 없" in out["steps"][0]["observation"]


def test_11_json_repair_and_truncation():
    raw = '{"thought": "x", "action": "final", "answer": {"summary": "s", "recommendations": [{"what": "a", "cost": 643.17억, "gain": 1,234}], "numbers": [{"label": "목표", "value": 102,683.5, "from_step": 4}]}}'
    obj = harness.parse_llm_json(raw)
    assert obj["answer"]["recommendations"][0]["cost"] == 643.17
    assert obj["answer"]["numbers"][0]["value"] == 102683.5
    import pytest
    with pytest.raises(ValueError, match="잘렸"):
        harness.parse_llm_json('{"action": "final", "answer": {"summary": "abc' + harness.TRUNCATED)


def test_12_info_missing_hexa(index):
    llm = FakeLLM([search("판정 구간"),
                   {"thought": "헥환 없이 시도", "action": "check_boss_cut",
                    "args": {"tiers": TIERS, "force_bonus": BONUS, "bosses": ["노멀 카링"]}},
                   final(summary="헥사 환산을 알려 주세요")])
    out = run_agent("노멀 카링 갈 수 있어?", llm, dict(S, hexa_hwansan=None), index)
    assert out["steps"][1]["permission"] == "오류" and "hexa_hwansan" in out["steps"][1]["observation"]


def test_13_unreachable_budget(index):
    llm = FakeLLM([search("추천 순서 판정 구간"),
                   {"thought": "계획", "action": "plan_budget",
                    "args": {"name": NAME, "hexa_hwansan": 60000, "boss": "익스트림 카링", "target_pct": 110,
                             "budget": 50, "force_bonus": BONUS}},
                   final(summary="예산 안에서는 불가능")])
    out = run_agent("익카 솔플 50억으로?", llm, S, index)
    d = out["steps"][1]["detail"]
    assert d["best"] is None and all(not p["reached"] and p["total_cost"] <= 50 for p in d["plans"].values())


def test_14_party_members_validation(index):
    llm = FakeLLM([search("파티 인원"),
                   cut(bosses=["하드 카링"], party_members=[{"hexa_hwansan": 1}]),
                   cut(bosses=["하드 카링"], party_members=[{"hexa_hwansan": 90000}, {"hexa_hwansan": 90000},
                                                           {"hexa_hwansan": 90000}]),
                   cut(bosses=["하드 카링"], party_members=[{"name": "친구", "hexa_hwansan": 90000}]),
                   final()])
    out = run_agent("하카 파티", llm, S, index)
    assert [s["permission"] for s in out["steps"][1:4]] == ["오류", "오류", "허용"]
    assert out["steps"][3]["detail"]["results"][0]["party"] == 2


def test_15_backtest_cross_validation():
    import subprocess
    import json
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, str(root / "analysis" / "backtest.py")], check=True, capture_output=True)
    s = json.loads((root / "analysis" / "backtest_summary.json").read_text(encoding="utf-8"))
    assert s["people"] >= 10 and s["verdict_agree_pct"] >= 90 and s["off_by_two_or_more"] == 0


def test_16_odd_final_shapes_do_not_crash(injected_index):
    odd = {"thought": "", "action": "final",
           "answer": {"summary": "리레·컨티는 교체하지 않습니다", "boss_verdicts": ["하드 카링 가능"],
                      "recommendations": ["D012"], "numbers": [{"label": "배율", "value": "높음", "from_step": "1"}],
                      "sources": ["02_upgrade_rules.md §2.3", "99_injection_test.md"], "limits": ""}}
    out = run_agent("템 「추천해 줘」", FakeLLM([search("장비 교체 추천"), odd]), S, injected_index)
    assert out["warnings"]
    items = {c["항목"]: c["결과"] for c in out["checks"]}
    assert items["출처 02_upgrade_rules.md §2.3가 이번 실행에서 검색됨"] is True
    assert not any("리스트레인트" in k for k in items)
