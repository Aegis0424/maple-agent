import calc
import tools


def test_parse_lines():
    assert calc.parse_line("INT : +12%", "INT")["main_pct"] == 12
    assert calc.parse_line("마력 : +9%", "INT")["att_pct"] == 9
    assert calc.parse_line("공격력 : +9%", "INT")["att_pct"] == 0
    assert calc.parse_line("보스 몬스터 공격 시 데미지 : +40%", "INT")["boss"] == 40
    assert calc.parse_line("캐릭터 기준 9레벨 당 INT : +2", "INT", 285)["main"] == 62
    assert calc.parse_line("INT +12%", "INT")["main_pct"] == 12
    assert calc.parse_line("보스 몬스터 데미지 +35%", "INT")["boss"] == 35
    assert calc.parse_line("몬스터 방어율 무시 +40%", "INT")["ied"] == 40
    assert calc.parse_line("캐릭터 기준 9레벨 당 INT +2", "INT", 290)["main"] == 64
    assert calc.parse_line("올스탯 +9%", "INT")["main_pct"] == 9


def test_ied_swap_roundtrip():
    p = {"M": 60000, "S": 15000, "A": 5000, "D": 90, "B": 300, "I": 95, "CD": 80, "F": 60, "P": 300, "AP": 100}
    old, new = calc.empty(), calc.empty()
    old["ied"], new["ied"] = 30, 40
    up = calc.apply(p, calc.swap_delta(old, new))
    back = calc.apply(up, calc.swap_delta(new, old))
    assert abs(back["I"] - 95) < 1e-9 and up["I"] > 95


def test_swap_same_options_is_neutral():
    ch = tools._char("예시캐릭터")
    p = calc.base_profile(ch["final"], ch["items"], ch["main"], ch["level"])
    it = ch["items"][3]
    o = calc.item_options(it, ch["main"], ch["level"])
    assert abs(calc.ratio(p, calc.swap_delta(o, o)) - 1) < 1e-12


def test_force_rules():
    assert calc.authentic_factor(380, 330) == 1.25
    assert abs(calc.authentic_factor(350, 330) - 1.10) < 1e-9
    assert abs(calc.authentic_factor(320, 330) - 0.90) < 1e-9
    assert calc.authentic_factor(200, 330) == 0.05
    assert calc.force_rel("어센틱", 380, 330) == 1.0
    assert calc.force_rel("아케인", 1350, 360) == 1.0
    assert calc.arcane_factor(1320, 1320) == 1.0


def test_curve_roundtrip_and_monotonic():
    import data_loader as dl
    c = dl.curve()
    assert abs(c.inv(c.lnG(87654)) - 87654) < 1
    assert c.scale(60000, 1.05) > 60000 and c.scale(120000, 1.05) - 120000 < (c.scale(60000, 1.05) - 60000) * 2
    assert abs(c.ratio(51568, 51568) - 1) < 1e-12


def test_no_swap_rings_never_candidates():
    res = tools.find_upgrades("예시캐릭터", 60000, top_n=30)
    ch = tools._char("예시캐릭터")
    locked = {i["item_equipment_slot"] for i in ch["items"] if i["item_name"] in calc.NO_SWAP}
    assert res["results"] and not any(r["slot"] in locked for r in res["results"])


def test_party_and_force_rules():
    r = tools.check_boss_cut(60000, [90, 110, 200], [50, 1350], party=3, bosses=["익스트림 스우"])
    assert r["results"][0]["verdict"] == "인원 초과"
    r = tools.check_boss_cut(60000, [90, 110, 200], [50, 1350], bosses=["노멀 발드릭스"], authentic_force=650)
    assert r["results"][0]["verdict"] == "포스 부족" and r["results"][0]["force_short"] == 50


def test_boss_preset_prefers_seed_ring_preset():
    import copy
    import character
    ch = copy.deepcopy(character.load("예시캐릭터", prefer_snapshot=True))
    seed = ch["items"]
    strong = [dict(i) for i in seed if i["item_name"] not in calc.NO_SWAP]
    strong[0] = dict(strong[0], potential_option_1="마력 +40%")
    ch.update(presets={1: strong, 2: seed}, active_preset=1, name="프리셋시험")
    out = tools.boss_setup(ch)
    assert out["preset"] == 2 and out["preset_mode"] == "자동"
    assert tools.boss_setup(ch, 1)["preset"] == 1


def test_preset_effect_parsing():
    hyper = {"use_preset_no": "1", "hyper_stat_preset_1": [
        {"stat_type": "INT", "stat_increase": "INT 150 증가"},
        {"stat_type": "보스 몬스터 공격 시 데미지 증가", "stat_increase": "보스 몬스터 공격 시 데미지 35% 증가"},
        {"stat_type": "방어율 무시", "stat_increase": "방어율 무시 30% 증가"}]}
    h = calc.hyper_effect(hyper, 1, "INT")
    assert h["main_np"] == 150 and h["boss"] == 35 and abs(h["ied"] - 30) < 1e-9
    ability = {"preset_no": 1, "ability_preset_1": {"ability_info": [
        {"ability_value": "보스 몬스터 공격 시 데미지 20% 증가"}, {"ability_value": "마력 21 증가"},
        {"ability_value": "STR 40 증가"}]}}
    a = calc.ability_effect(ability, 1, "INT")
    assert a["boss"] == 20 and a["att"] == 21 and a["main"] == 0
    union = {"use_preset_no": 1, "union_raider_preset_1": {
        "union_raider_stat": ["INT 80 증가", "크리티컬 데미지 20.00% 증가"], "union_occupied_stat": ["보스 몬스터 공격 시 데미지 40% 증가"]}}
    u = calc.union_effect(union, 1, "INT")
    assert u["main_np"] == 80 and u["crit_dmg"] == 20 and u["boss"] == 40


def test_master_label_and_anchor_tracks_changes():
    lb = calc.master_label(5, True)
    assert lb["att"] == 30 + 3 + 4 + 60 and lb["main"] == 90 + 5 + 5 + 140
    tools.CONTEXT.update(prefer_snapshot=True, anchor_session={}, persist_names=set(), label_n=0, label_plus=False)
    tools.save_anchor("예시캐릭터", 60000)
    assert tools.anchor_of("예시캐릭터")["hexa_hwansan"] == 60000
    tools.CONTEXT["label_n"], tools.CONTEXT["label_plus"] = 5, True
    up = tools.anchor_of("예시캐릭터")
    assert up["hexa_hwansan"] > 60000 and up["site_hwansan"] == 60000
    tools.CONTEXT["label_n"], tools.CONTEXT["label_plus"] = 0, False


def test_party_members_and_evaluate_steps():
    r = tools.check_boss_cut(60000, [90, 110, 200], [50, 1350], bosses=["하드 카링"],
                             party_members=[{"hexa_hwansan": 95000}, {"hexa_hwansan": 80000}])["results"][0]
    assert r["party"] == 3 and abs(r["ratio"] - r["my_ratio"] - r["members_ratio"]) < 0.11
    plan = tools.plan_budget("예시캐릭터", 60000, boss="노멀 카링", target_pct=110, strategy="혼합")["plans"]["혼합"]
    full = tools.evaluate_steps("예시캐릭터", 60000, plan["steps"])
    assert abs(full["hexa_hwansan"] - plan["final_hwansan"]) <= 2
    part = tools.evaluate_steps("예시캐릭터", 60000, plan["steps"][1:])
    assert part["hexa_hwansan"] < full["hexa_hwansan"] and part["cost"] < full["cost"]
