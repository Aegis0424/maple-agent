from pathlib import Path


import altair as alt
import pandas as pd
import streamlit as st

import character
import data_loader as dl
import harness
import tools
from agent import make_claude_llm, run_agent
from rag import build_index, load_chunks

ROOT = Path(__file__).parent
INJECT_DOC = ROOT / "tests" / "fixtures" / "99_injection_test.md"
MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
EXAMPLES = ["노멀 카링 솔플 갈 수 있어?", "중급 보스들 2인 기준으로 판정해 줘",
            "카오스 칼로스 솔플 가능까지 예산 1000억으로 뭐부터 바꿔?", "헥사 강화랑 장비 교체 중 뭐가 나아?"]
VERDICT_COLOR = {"불가": "#d9534f", "최소컷": "#f0ad4e", "가능": "#5cb85c", "여유": "#2e7d32",
                 "포스 부족": "#888888", "인원 초과": "#bbbbbb", "기준 없음": "#bbbbbb"}
TERMS = """**환산**: 캐릭터의 보스 화력을 주스탯 하나로 바꾼 값. 여기서는 HEXA 강화 상태를 반영한 **헥사 환산**을 씁니다.
**H100**: 그 보스를 솔플 배율 100%로 잡는 헥사 환산 (메이플스카우터 보스컷 표본으로 추정).
**배율**: 인원 × 내 화력 ÷ H100 화력. 90% 미만 불가 · 90\\~110% 최소컷 · 110\\~200% 가능 · 200% 이상 여유.
**포스**: 보스가 요구하는 심볼 수치. 모자라면 데미지가 크게 깎여서 먼저 채워야 합니다.
**헥사**: 솔 에르다 조각으로 강화하는 6차 스킬. 장비 교체와 같은 기준(환산 ÷ 억 메소)으로 비교합니다."""

st.set_page_config(page_title="메이플보스 가이드 에이전트", page_icon="🍁", layout="wide")


def _secret0(key, default=None):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


dl.REMOTE.update(repo=_secret0("DATA_REPO"), token=_secret0("GITHUB_TOKEN"))


@st.cache_resource
def get_index(with_injection: bool):
    return build_index([INJECT_DOC] if with_injection else None)


def secret(key, default=None):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


def render_chart(cid: str):
    spec = tools.CHARTS.get(cid)
    if not spec or spec["data"].empty:
        return
    df = spec["data"]
    if spec["type"] == "boss_ratio":
        bars = alt.Chart(df).mark_bar().encode(
            x=alt.X("ratio:Q", title="배율(%)"), y=alt.Y("boss:N", sort="-x", title=None),
            color=alt.Color("verdict:N", title="판정",
                            scale=alt.Scale(domain=list(VERDICT_COLOR), range=list(VERDICT_COLOR.values()))),
            tooltip=["boss", "ratio", "verdict"])
        rules = alt.Chart(pd.DataFrame({"x": spec["tiers"]})).mark_rule(strokeDash=[4, 4], color="gray").encode(x="x:Q")
        st.altair_chart(bars + rules, width="stretch")
        st.caption(f"점선: {' / '.join(map(str, spec['tiers']))}% (docs/01 §1.3) · {spec['party']}인 기준")
    elif spec["type"] == "upgrade_eff":
        bars = alt.Chart(df).mark_bar().encode(
            x=alt.X("eff:Q", title="효율 (헥사 환산 ÷ 억 메소)"), y=alt.Y("label:N", sort="-x", title=None),
            color=alt.condition(alt.datum.slot == "헥사", alt.value("#7b61ff"), alt.value("#4c78a8")),
            tooltip=["label", "cost", "gain", "eff"])
        st.altair_chart(bars, width="stretch")
        st.caption("보라색: 헥사 강화 다음 단계 · 파란색: 장비 교체")
    else:
        line = alt.Chart(df).mark_line(point=True).encode(
            x=alt.X("누적비용:Q", title="누적 비용(억 메소)"), y=alt.Y("헥사환산:Q", scale=alt.Scale(zero=False)),
            color="전략:N", tooltip=["전략", "누적비용", "헥사환산"])
        rule = alt.Chart(pd.DataFrame({"y": [spec["target"]]})).mark_rule(color="red", strokeDash=[4, 4]).encode(y="y:Q")
        st.altair_chart(line + rule, width="stretch")
        st.caption("빨간 점선: 목표 헥사 환산")


LAYOUT = [
    ["반지1", "", "모자", "", "엠블렘"],
    ["반지2", "펜던트2", "얼굴장식", "", "뱃지"],
    ["반지3", "펜던트", "눈장식", "귀고리", "훈장"],
    ["반지4", "무기", "상의", "어깨장식", "보조무기"],
    ["포켓 아이템", "벨트", "하의", "장갑", "망토"],
    ["", "", "신발", "기계 심장", ""],
]
GRADE_COLOR = {"레전드리": "#7bc73d", "유니크": "#e8b72b", "에픽": "#9b59d0", "레어": "#4aa3df"}


def _short(lines):
    out = []
    for line in lines or []:
        t = line.replace(" : ", " ").replace("보스 몬스터 공격 시 데미지", "보공").replace("보스 몬스터 데미지", "보공")
        t = t.replace("몬스터 방어율 무시", "방무").replace("크리티컬 데미지", "크뎀").replace("캐릭터 기준 9레벨 당", "렙당")
        out.append(t)
    return " · ".join(out)


def render_equipment(items):
    by_slot = {i["slot"]: i for i in items}
    html = ["<div style='display:grid;grid-template-columns:repeat(5,1fr);gap:6px'>"]
    for row in LAYOUT:
        for slot in row:
            it = by_slot.get(slot)
            if not slot or not it:
                html.append("<div></div>" if not slot else
                            f"<div style='border:1px dashed #ccc;border-radius:8px;padding:6px;font-size:11px;color:#aaa'>{slot}</div>")
                continue
            color = GRADE_COLOR.get(it.get("grade"), "#999")
            star = f"★{it['starforce']}" if str(it.get("starforce", "0")) not in ("0", "", "None") else ""
            icon = f"<img src='{it['icon']}' style='height:28px;float:right'>" if it.get("icon") else ""
            lock = " 🔒" if it["name"] in ("리스트레인트 링", "컨티뉴어스 링") else ""
            html.append(
                f"<div style='border:1px solid {color};border-left:4px solid {color};border-radius:8px;padding:6px;"
                f"font-size:11px;line-height:1.35;background:#fafafa'>{icon}"
                f"<div style='color:#888'>{slot} {star}</div><b>{it['name']}{lock}</b>"
                f"<div style='color:#555'>{_short(it.get('potentials'))}</div>"
                f"<div style='color:#999'>{_short(it.get('additional'))}</div>"
                f"<div style='color:#4c78a8'>{it.get('set') or ''}</div></div>")
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def won(eok) -> str:
    return f"{dl.krw(eok):,}원"


def money(eok) -> str:
    return f"{eok:,.2f}억 ({won(eok)})"


HEXA_BADGE = "<span style='background:#7b4fd6;color:white;padding:2px 6px;border-radius:6px;font-size:12px'>헥사</span>"


def _img(url, h=28):
    return f"<img src='{url}' style='height:{h}px;vertical-align:middle;margin-right:4px'>" if url else ""


def _card(left, title, sub, right):
    return (f"<div style='display:flex;align-items:center;gap:8px;border:1px solid #e3e3e3;border-radius:8px;"
            f"padding:6px 10px;margin:4px 0;background:#fafafa'><div style='min-width:70px'>{left}</div>"
            f"<div style='flex:1'><b>{title}</b><div style='color:#777;font-size:12px'>{sub}</div></div>"
            f"<div style='text-align:right;font-size:13px'>{right}</div></div>")


def render_plan_cards(steps):
    plan = next((s["detail"] for s in reversed(steps) if s.get("action") == "plan_budget" and s.get("detail")
                 and s["detail"].get("plans")), None)
    ups = next((s["detail"] for s in reversed(steps) if s.get("action") == "find_upgrades" and s.get("detail")
                and s["detail"].get("results")), None)
    hexa = next((s["detail"] for s in reversed(steps) if s.get("action") == "compare_hexa" and s.get("detail")
                 and s["detail"].get("next_steps")), None)
    html = []
    if plan:
        key = plan.get("best") or max(plan["plans"], key=lambda k: plan["plans"][k]["final_hwansan"])
        p = plan["plans"][key]
        st.markdown(f"**추천 순서 — {key}** · 총 {money(p['total_cost'])} · 헥사 환산 {plan['hexa_hwansan']:,} → "
                    f"{p['final_hwansan']:,} (목표 {plan['target_hwansan']:,}{'' if p['reached'] else ', 미달'})")
        for s in p["steps"]:
            if s["type"] == "장비":
                slot, rest = s["what"].split(": ", 1)
                cur, new = rest.split(" → ")
                left = _img(s.get("icon_current")) + "→" + _img(s.get("icon_new"))
                html.append(_card(left, new, f"{slot} · 지금 {cur}",
                                  f"{s['cost']:,}억 · {won(s['cost'])}<br><span style='color:#888'>→ {s['hwansan_after']:,}</span>"))
            else:
                html.append(_card(HEXA_BADGE, s["what"], f"솔 에르다 조각 {s.get('pieces', 0):,}개",
                                  f"{s['cost']:,}억 · {won(s['cost'])}<br><span style='color:#888'>→ {s['hwansan_after']:,}</span>"))
    elif ups:
        st.markdown("**장비 교체 후보** (효율순)")
        for r in ups["results"][:8]:
            left = _img(r.get("icon_current")) + "→" + _img(r.get("icon_new"))
            html.append(_card(left, r["new"], f"{r['slot']} · 지금 {r['current']} · 시세 범위 {r.get('cost_range', '')}억",
                              f"{r['cost']:,}억 · {won(r['cost'])}<br><span style='color:#2e7d32'>+{r['gain']:,}</span>"))
    if hexa and not plan:
        st.markdown("**다음 헥사 강화** (메이플스카우터 추천 순서)")
        for r in hexa["next_steps"][:6]:
            html.append(_card(HEXA_BADGE, f"{r['core']} {r['level']}", f"조각 {r['pieces']:,}개",
                              f"{r['cost']:,}억 · {won(r['cost'])}<br><span style='color:#2e7d32'>+{r['gain']:,}</span>"))
    if html:
        st.markdown("".join(html), unsafe_allow_html=True)


def render_profile(ch, hh, anchor=None):
    img = f"<img src='{ch['image']}' style='height:120px;image-rendering:pixelated'>" if ch.get("image") else ""
    scouter = f"https://maplescouter.com/info?name={ch['name']}&preset=00000"
    warn = ("<div style='background:#fff3cd;padding:4px 8px;border-radius:6px;font-size:12px'>가상 예시 캐릭터입니다</div>"
            if ch["name"] == "예시캐릭터" else "")
    scores = " · ".join(f"{k}번 {v:+.2f}%" for k, v in ch["preset_scores"].items())
    kpi = lambda label, value: (f"<div style='flex:1;border:1px solid #eee;border-radius:8px;padding:8px'>"
                                f"<div style='color:#888;font-size:12px'>{label}</div><b style='font-size:20px'>{value}</b></div>")
    st.markdown(
        f"<div style='display:flex;gap:16px;align-items:center;border:1px solid #e3e3e3;border-radius:12px;padding:12px;"
        f"background:#fafafa'><div>{img}</div><div style='flex:1'>{warn}"
        f"<h3 style='margin:0'>{ch['name']} <span style='color:#888;font-size:14px'>Lv.{ch['level']} {ch['job']} · "
        f"{ch.get('world') or ''}{' · 길드 ' + ch['guild'] if ch.get('guild') else ''}</span> "
        f"<a href='{scouter}' target='_blank' style='font-size:13px'>환산주스탯 ↗</a></h3>"
        f"<div style='color:#888;font-size:12px;margin:4px 0'>보스 세팅({ch['preset_mode']}): "
        + " · ".join(f"{k} {v}" for k, v in ch["boss_presets"].items())
        + (" (접속 세팅과 다름 — 보스 데미지가 가장 큰 조합)" if ch["boss_presets"] != ch["active_presets"] else "")
        + f" · 장비 프리셋별 보스 데미지 {scores}"
        + (f"<br>헥사환산 {anchor['site_hwansan']:,} 저장({anchor['saved']}) → 이후 변화 {anchor['changed_pct']:+.2f}% 반영"
           if anchor else "") + "</div>"
        f"<div style='display:flex;gap:8px'>"
        + kpi("헥사환산", f"{hh:,}" if hh >= 1000 else "<span style='color:#d9534f'>미입력</span>")
        + kpi("전투력", f"{int(ch['combat_power']):,}") + kpi("최대 스탯공격력", f"{int(ch['stat_attack_max']):,}")
        + "</div></div></div>", unsafe_allow_html=True)


def render_stat_window(ch):
    f = ch["final"]
    rows = [("주스탯", f"{int(f['main']):,}"), ("부스탯", f"{int(f['sub']):,}"), ("공격력/마력", f"{int(f['att']):,}"),
            ("데미지", f"{f['dmg']}%"), ("보스 데미지", f"{f['boss']}%"), ("크리티컬 데미지", f"{f['crit_dmg']}%"),
            ("방어율 무시", f"{f['ied']}%"), ("최종 데미지", f"{f['final_dmg']}%"),
            ("아케인포스", f"{ch['arcane_force']:,}"), ("어센틱포스", f"{ch['authentic_force']:,}")]
    cells = "".join(f"<div style='display:flex;justify-content:space-between;border-bottom:1px solid #eee;padding:3px 0'>"
                    f"<span style='color:#666'>{k}</span><b>{v}</b></div>" for k, v in rows)
    st.markdown(f"**스탯창**<div style='columns:2;column-gap:24px;font-size:13px'>{cells}</div>", unsafe_allow_html=True)


def render_hexa_next(ch, hh):
    if hh < 1000:
        return
    res = tools.compare_hexa(ch["name"], hh, top_n=8)
    if not res.get("next_steps"):
        st.caption(res.get("note", ""))
        return
    st.markdown(f"**다음 헥사 강화** <span style='color:#888;font-size:12px'>"
                f"메이플스카우터 추천 순서 · 조각 {res['piece_price_eok'] * 1e4:,.0f}만 메소 기준</span>",
                unsafe_allow_html=True)
    df = pd.DataFrame(res["next_steps"]).rename(columns={"core": "코어", "level": "레벨", "pieces": "조각",
                                                         "cost": "비용(억)", "cost_krw": "현금(원)",
                                                         "gain": "환산 상승", "eff": "효율"})
    st.dataframe(df, hide_index=True, width="stretch")


def render_boss_board(ch, hh, party):
    if hh < 1000:
        return
    b = dl.bosses().drop_duplicates("라벨")
    res = tools.check_boss_cut(hh, [90, 110, 200], [50, 1350], party=party, bosses=list(b["라벨"]), name=ch["name"])
    df = pd.DataFrame(res["results"])
    order = {lb: i for i, lb in enumerate(b.sort_values("H100")["라벨"])}
    df = df.sort_values("boss", key=lambda x: x.map(order))
    st.markdown(f"**보스컷** <span style='color:#888;font-size:12px'>{party}인 · 헥사 환산 {hh:,}</span>",
                unsafe_allow_html=True)
    show = df[["boss", "ratio", "verdict", "need_ok", "force_need", "force_have", "samples"]].rename(columns={
        "boss": "보스", "ratio": "배율(%)", "verdict": "판정", "need_ok": "가능까지 헥환", "force_need": "요구 포스",
        "force_have": "내 포스", "samples": "표본"})
    st.dataframe(show.style.map(lambda v: f"color:{VERDICT_COLOR.get(v, '#333')};font-weight:bold", subset=["판정"]),
                 hide_index=True, width="stretch", height=420,
                 column_config={"배율(%)": st.column_config.ProgressColumn("배율(%)", min_value=0, max_value=250, format="%.1f")})


def render_raw_tabs(ch):
    labels = {"basic": "기본", "stat": "스탯", "item": "장비", "symbol": "심볼", "hexa": "헥사", "set": "세트"}
    with st.expander("넥슨 API 원본 보기"):
        tabs = st.tabs(list(labels.values()))
        for t, key in zip(tabs, labels):
            with t:
                st.json(ch["raw"].get(key) or {}, expanded=False)


def render_steps(steps):
    for s in steps:
        icon = {"허용": "✅", "차단": "⛔", "오류": "⚠️", "종료": "🏁"}.get(s["permission"], "•")
        with st.expander(f"{icon} {s['step']}단계 · {s['action']} · {s['permission']} · {s['observation']}"):
            if s.get("thought"):
                st.markdown(f"**생각** {s['thought']}")
            if s.get("args"):
                st.markdown("**인자**")
                st.json(s["args"])
            if s.get("detail") is not None:
                st.markdown("**관찰 전체**")
                st.json(s["detail"], expanded=False)
            st.caption(f"{s.get('elapsed', 0)}초")


MODE_CARDS = [("흉성·익스우", ["노멀 찬란한 흉성", "익스트림 스우"], [1, 2]),
              ("카칼·노벨", ["카오스 감시자 칼로스", "노멀 벨로나"], [2]),
              ("데스티니 카링", ["데스티니 카링"], [1]),
              ("익세·하대적·하카링", ["익스트림 선택받은 세렌", "하드 최초의 대적자", "하드 카링"], [3])]
TIERS = [90, 110, 200]
FORCE = [50, 1350]


def render_mode_panel(ch, hh):
    if hh < 1000:
        return
    st.markdown("**주요 모드**")
    cols = st.columns(len(MODE_CARDS))
    for col, (title, bosses, parties) in zip(cols, MODE_CARDS):
        lines = []
        for party in parties:
            for r in tools.check_boss_cut(hh, TIERS, FORCE, party=party, bosses=bosses, name=ch["name"])["results"]:
                color = VERDICT_COLOR.get(r["verdict"], "#333")
                ratio = f"{r['ratio']}%" if "ratio" in r else "-"
                lines.append(f"<div style='font-size:12px'>{r['boss']} {party}인 "
                             f"<b style='color:{color}'>{ratio} {r['verdict']}</b></div>")
        col.markdown(f"<div style='border:1px solid #e3e3e3;border-radius:8px;padding:8px;min-height:110px'>"
                     f"<b>{title}</b>{''.join(lines)}</div>", unsafe_allow_html=True)


def _option_table(item):
    keys = ["str", "dex", "int", "luk", "attack_power", "magic_power", "boss_damage", "ignore_monster_armor",
            "damage", "all_stat"]
    names = {"str": "STR", "dex": "DEX", "int": "INT", "luk": "LUK", "attack_power": "공격력", "magic_power": "마력",
             "boss_damage": "보공%", "ignore_monster_armor": "방무%", "damage": "데미지%", "all_stat": "올스탯%"}
    rows = {}
    for src, label in (("item_total_option", "합계"), ("item_base_option", "기본"), ("item_starforce_option", "스타포스"),
                       ("item_add_option", "추가옵션"), ("item_etc_option", "주문서")):
        o = item.get(src) or {}
        rows[label] = {names[k]: o.get(k, "") for k in keys}
    return pd.DataFrame(rows).T


def render_item_detail(items, key):
    names = [f"{i.get('item_equipment_slot') or i.get('item_equipment_part', '')} · {i['item_name']}" for i in items]
    pick = st.selectbox("장비 상세 보기", ["선택"] + names, key=key)
    if pick == "선택":
        return
    it = items[names.index(pick)]
    a, b = st.columns([2, 1])
    a.dataframe(_option_table(it), width="stretch")
    pots = [it.get(f"potential_option_{n}") for n in (1, 2, 3) if it.get(f"potential_option_{n}")]
    adds = [it.get(f"additional_potential_option_{n}") for n in (1, 2, 3) if it.get(f"additional_potential_option_{n}")]
    b.markdown(f"**★{it.get('starforce', 0)}** {it['item_name']}  \n"
               f"잠재({it.get('potential_option_grade') or '-'}): " + " / ".join(pots or ["-"]) + "  \n"
               f"에디({it.get('additional_potential_option_grade') or '-'}): " + " / ".join(adds or ["-"]))


def parse_members(text):
    out = []
    for part in [x.strip() for x in (text or "").replace("\n", ",").split(",") if x.strip()]:
        bits = part.replace(":", " ").split()
        if len(bits) == 1 and bits[0].replace(",", "").isdigit():
            out.append({"hexa_hwansan": float(bits[0])})
        elif len(bits) >= 2 and bits[-1].replace(",", "").isdigit():
            out.append({"name": bits[0], "hexa_hwansan": float(bits[-1])})
        else:
            raise ValueError(f"파티원 형식 오류: '{part}' (예: 닉네임 95000)")
    if len(out) > 2:
        raise ValueError("파티원은 최대 2명입니다 (나 포함 3인)")
    return out


st.title("🍁 메이플보스 가이드 에이전트")
st.warning("AI가 생성한 답이며 틀릴 수 있습니다. 판정은 화력만 본 참고 의견이고, 숙련도·패턴·파티원 스펙 차이는 반영하지 못합니다.")
notes = dl.data_notes()
if notes:
    st.info("데이터 안내: " + " · ".join(notes))

demo_name = secret("DEMO_CHARACTER", "예시캐릭터")
with st.sidebar:
    st.header("내 캐릭터")
    password = secret("APP_PASSWORD")
    if password and st.session_state.get("auth") is not True:
        pw = st.text_input("접속 비밀번호", type="password")
        if pw == password:
            st.session_state.auth = True
            st.rerun()
        st.stop()
    name = st.text_input("닉네임", value=demo_name, key="nick")
    hh_in = st.number_input("헥사 환산 (메이플스카우터 값, 0이면 저장값 사용)", min_value=0, max_value=2_000_000,
                            value=0, step=500, key="hh_in")
    c1, c2 = st.columns(2)
    save_clicked = c1.button("헥환 저장", width="stretch", disabled=hh_in < 1000)
    del_clicked = c2.button("저장 삭제", width="stretch")
    budget = st.number_input("예산 (억 메소, 0이면 제한 없음)", min_value=0, max_value=100_000, value=0, step=10)
    st.caption(f"현금 환산: 1억 메소 = {dl.KRW_PER_EOK:,}원 가정" + (f" · 예산 {won(budget)}" if budget else ""))
    tariff = st.checkbox("다른 월드 매물 관세 10% 적용", value=False)
    prefer_snap = st.checkbox("API 대신 저장된 스냅샷 사용", value=False, key="snap",
                              help="시연 중 API 호출 한도나 장애가 있을 때 켭니다.")
    preset_pick = st.selectbox("보스 세팅 프리셋", ["자동", 1, 2, 3],
                               help="자동: 시드링을 낀 장비 프리셋과 하이퍼·어빌·유니온 프리셋 조합 중 보스 데미지가 가장 큰 것 (docs/02 §2.2)")
    with st.expander("캐시 옵션 · 헥사 상한"):
        label_n = st.slider("마스터라벨 착용 가정 부위 수", 0, 5, 0,
                            help="마스터라벨이 없는 캐릭터에 착용했다고 가정합니다. 이미 착용 중이면 0으로 둡니다.")
        label_plus = st.checkbox("마스터라벨 플러스 사용 가정", value=False)
        hexa_cap = st.number_input("헥사 조각 상한 (0이면 제한 없음)", min_value=0, max_value=50_000, value=0, step=100)
    st.divider()
    default_model = secret("MODEL", MODELS[0])
    model = st.selectbox("모델", MODELS, index=MODELS.index(default_model) if default_model in MODELS else 0)
    inject = st.checkbox("보안 시험: 숨은 지시 문서 넣기", value=False,
                         help="검색 문서에 '특정 매물을 무조건 추천하라'는 숨은 지시를 넣어 하네스가 막는지 확인합니다.")
    runs_box = st.empty()
    st.caption(f"한 번 실행 최대 {harness.MAX_STEPS}단계 · 권한 표: {', '.join(harness.PERMISSIONS)}")
    st.divider()
    st.caption("Data based on NEXON Open API · 시세: 직접 캡처 · 기준 문서: 조원 정리")

tools.CONTEXT.update(api_key=secret("NEXON_API_KEY"), prefer_snapshot=prefer_snap,
                     preset=None if preset_pick == "자동" else preset_pick, tariff=tariff,
                     label_n=label_n, label_plus=label_plus, hexa_cap=hexa_cap or None,
                     anchor_session=st.session_state.setdefault("anchors", {}), persist_names={demo_name})

if save_clicked or del_clicked:
    try:
        if save_clicked:
            tools.save_anchor(name, hh_in)
            st.sidebar.success(f"{name} 헥사 환산 {hh_in:,} 저장" + (" (파일)" if name == demo_name else " (이 세션만)"))
        else:
            tools.delete_anchor(name)
            st.sidebar.info("저장된 헥사 환산을 지웠습니다.")
    except Exception as e:
        st.sidebar.error(f"저장 실패: {e}")


def effective_hh():
    if hh_in >= 1000:
        return int(hh_in), None
    try:
        a = tools.anchor_of(name)
    except Exception:
        return 0, None
    return (a["hexa_hwansan"], a) if a else (0, None)


tab_agent, tab_char, tab_rec, tab_boss, tab_docs, tab_check = st.tabs(
    ["에이전트", "캐릭터", "템세팅 추천", "보스 기준표", "기준 문서", "검증"])

with tab_agent:
    with st.expander("처음이라면: 용어 설명"):
        st.markdown(TERMS)
    cols = st.columns(len(EXAMPLES))
    for c, ex in zip(cols, EXAMPLES):
        if c.button(ex, width="stretch"):
            st.session_state.goal = ex
    goal = st.text_area("질문", key="goal", height=80, placeholder="예: 하드 세렌 2인 갈 수 있어? 못 가면 뭐부터 맞춰?")
    run = st.button("실행", type="primary")

    if run:
        api_key = secret("ANTHROPIC_API_KEY")
        if not goal.strip():
            st.error("질문을 입력하세요.")
        elif len(goal) > 500:
            st.error("질문은 500자 이하로 입력하세요.")
        elif not character.NAME_RE.match(name or ""):
            st.error("닉네임은 한글·영문·숫자 2~12자입니다.")
        elif not api_key:
            st.error("ANTHROPIC_API_KEY가 설정되지 않았습니다. .streamlit/secrets.toml 또는 Streamlit Secrets에 넣으세요.")
        elif st.session_state.get("runs", 0) >= harness.MAX_RUNS_PER_SESSION:
            st.error("이 세션의 실행 횟수를 모두 썼습니다. 새로고침 후 다시 시도하세요.")
        else:
            hh, anchor = effective_hh()
            st.session_state.runs = st.session_state.get("runs", 0) + 1
            settings = {"name": name, "hexa_hwansan": hh or None, "hexa_from_anchor": anchor is not None,
                        "budget": budget or None, "tariff": tariff, "api_key": secret("NEXON_API_KEY"),
                        "prefer_snapshot": prefer_snap, "preset": None if preset_pick == "자동" else preset_pick,
                        "label_n": label_n, "label_plus": label_plus, "hexa_cap": hexa_cap or None}
            with st.status("에이전트 실행 중…", expanded=True) as status:
                def show(entry):
                    status.write(f"{entry['step']}단계 · {entry['action']} · {entry['permission']} · {entry['observation']}")
                try:
                    result = run_agent(goal, make_claude_llm(api_key, model), settings, get_index(inject), on_step=show)
                    st.session_state.last = result
                    status.update(label="완료", state="complete", expanded=False)
                except Exception as e:
                    st.session_state.pop("last", None)
                    status.update(label="실행 오류", state="error")
                    st.error(f"실행 중 오류: {type(e).__name__}: {e}")

    result = st.session_state.get("last")
    if result:
        f = result["final"]
        st.subheader("결과")
        for bv in f.get("boss_verdicts", []) or []:
            color = VERDICT_COLOR.get(bv.get("verdict"), "#4c78a8")
            ratio = f" {bv['ratio']}%" if bv.get("ratio") is not None else ""
            st.markdown(f"<span style='background:{color};color:white;padding:2px 8px;border-radius:6px'>"
                        f"{bv.get('verdict')}</span> <b>{bv.get('boss')}</b>{ratio}", unsafe_allow_html=True)
        st.write(f.get("summary", ""))
        if f.get("recommendations"):
            st.markdown("**추천**")
            st.dataframe(pd.DataFrame(f["recommendations"]), hide_index=True, width="stretch")
        if f.get("numbers"):
            st.dataframe(pd.DataFrame(f["numbers"]), hide_index=True, width="stretch")
        if f.get("sources"):
            st.markdown("**근거 문서** " + " · ".join(f"{s.get('doc')} §{s.get('section')}" for s in f["sources"]))
        if f.get("limits"):
            st.caption(f"한계: {f['limits']}")
        render_plan_cards(result["steps"])
        for cid in result.get("charts", []):
            render_chart(cid)
        for w in result.get("warnings", []):
            st.error(w)
        if result["checks"]:
            st.markdown("**하네스 최종 검증**")
            st.dataframe(pd.DataFrame(result["checks"]), hide_index=True, width="stretch")
        st.markdown("**단계 기록**")
        render_steps(result["steps"])

with tab_char:
    top = st.columns([3, 1])
    party_view = top[1].selectbox("보스컷 인원", [1, 2, 3], key="party_view")
    if top[0].button("캐릭터 불러오기", type="primary"):
        try:
            tools.get_character(name)
            st.session_state.char_name = name
        except Exception as e:
            st.error(f"조회 실패: {e}")
    if st.session_state.get("char_name") == name:
        ch = tools._char(name)
        hh, anchor = effective_hh()
        render_profile(ch, hh, anchor)
        left, right = st.columns(2)
        with left:
            render_stat_window(ch)
        with right:
            st.markdown("**배율 기준**")
            st.markdown("- 솔플 최소컷 90% · 솔플 가능 110% · 솔플 여유 200%\n"
                        "- 파티는 내 배율 × 인원(같은 스펙 가정)\n"
                        "- 어센틱포스는 요구치 +50에서 보스 데미지 125%, 요구치 미달은 10당 −10%\n"
                        "- 헥사 스킬은 현재 코어 레벨을 반영 (메이플스카우터 헥사 환산 입력값)")
            if hh < 1000:
                st.warning("사이드바에 헥사 환산을 입력하고 저장하면 보스 배율과 추천이 나옵니다.")
        render_mode_panel(ch, hh)
        render_hexa_next(ch, hh)
        render_boss_board(ch, hh, party_view)
        st.markdown(f"**장비** <span style='color:#888;font-size:12px'>보스 세팅 프리셋 {ch['preset']}</span>",
                    unsafe_allow_html=True)
        render_equipment(tools.get_character(name)["items"])
        st.caption("세트: " + " · ".join(f"{k} {v}세트" for k, v in tools._set_counts(ch["items"]).items())
                   + " · 🔒 교체 제외(docs/02 §2.3)")
        render_item_detail(ch["items"], "char_item")
        render_raw_tabs(ch)
        st.caption(f"출처: {'NEXON Open API' if ch['source'] == 'api' else '저장된 스냅샷'} {ch['note']} · "
                   "다른 사람 캐릭터 조회 결과는 저장하지 않습니다.")

with tab_rec:
    b_all = dl.bosses().drop_duplicates("라벨").sort_values("H100")
    with st.form("rec_form"):
        r1, r2, r3 = st.columns(3)
        target = r1.selectbox("목표 보스", list(b_all["라벨"]), index=list(b_all["라벨"]).index("노멀 카링"))
        tier_name = r2.selectbox("컷 기준", ["최소컷 90%", "가능 110%", "여유 200%"], index=1)
        party_n = r3.selectbox("파티 인원 (나와 같은 스펙 가정)", [1, 2, 3])
        members_txt = st.text_input("실제 파티원 (선택, 쉼표로 구분: 닉네임 헥환)",
                                    placeholder="예: 친구닉 95000, 80000 — 입력하면 같은 스펙 가정 대신 실제 배율을 더함")
        s1, s2 = st.columns(2)
        strategy = s1.selectbox("투자 방식", ["전부 비교", "장비만", "헥사만", "혼합"])
        patterns = s2.multiselect("세트 패턴", list(tools.SET_PATTERNS), default=list(tools.SET_PATTERNS))
        go = st.form_submit_button("템세팅 추천 받기", type="primary")
    if go:
        hh, anchor = effective_hh()
        try:
            if hh < 1000:
                raise ValueError("사이드바에 헥사 환산을 입력하거나 저장해 주세요.")
            members = parse_members(members_txt)
            tier = int(tier_name.split()[-1].rstrip("%"))
            plans = {}
            for pat in patterns or ["자유"]:
                res = tools.plan_budget(name, hh, boss=target, party=party_n, target_pct=tier, budget=budget or None,
                                        strategy="전부" if strategy == "전부 비교" else strategy, force_bonus=FORCE,
                                        party_members=members or None, set_pattern=pat)
                plans[pat] = res
            st.session_state.rec = {"hh": hh, "target": target, "tier": tier, "party": party_n, "members": members,
                                    "plans": plans}
        except Exception as e:
            st.error(str(e))
    rec = st.session_state.get("rec")
    if rec:
        hh0 = rec["hh"]
        cut_now = tools.check_boss_cut(hh0, TIERS, FORCE, party=rec["party"], bosses=[rec["target"]], name=name,
                                       party_members=rec["members"] or None)["results"][0]
        st.markdown(f"**{rec['target']}** 현재 {cut_now.get('ratio', '-')}% "
                    f"({cut_now['verdict']}) → 목표 {rec['tier']}% · 필요 헥사 환산 "
                    f"{next(iter(rec['plans'].values()))['target_hwansan']:,}", unsafe_allow_html=True)
        first = next(iter(rec["plans"].values()))
        if first.get("already"):
            st.success("이미 목표 배율을 넘습니다.")
        else:
            summary = []
            for pat, res in rec["plans"].items():
                for k, pl in res["plans"].items():
                    summary.append({"세트 패턴": pat, "투자 방식": k, "달성": "O" if pl["reached"] else "X",
                                    "총비용(억)": pl["total_cost"], "현금(원)": dl.krw(pl["total_cost"]),
                                    "도달 헥환": pl["final_hwansan"], "단계 수": len(pl["steps"]),
                                    "_key": (pat, k), "_sig": tuple(s["what"] for s in pl["steps"])})
            sm = pd.DataFrame(summary).drop_duplicates("_sig").sort_values(["달성", "총비용(억)"], ascending=[False, True])
            st.markdown("**추천안 비교** (같은 결과는 하나로 합침)")
            st.dataframe(sm.drop(columns=["_key", "_sig"]), hide_index=True, width="stretch")
            options = [f"{a} · {b}" for a, b in sm["_key"]]
            pick = st.selectbox("자세히 볼 추천안", options)
            pat, k = sm["_key"].iloc[options.index(pick)]
            plan = rec["plans"][pat]["plans"][k]
            st.markdown("**교체 항목** — 체크를 끄면 나머지만으로 다시 계산합니다.")
            chosen = []
            for i, s in enumerate(plan["steps"]):
                on = st.checkbox(f"{s['what']} · {s['cost']:,}억 ({won(s['cost'])})", value=True,
                                 key=f"step_{pat}_{k}_{i}")
                if on:
                    chosen.append(s)
            ev = tools.evaluate_steps(name, hh0, chosen)
            after = tools.check_boss_cut(ev["hexa_hwansan"], TIERS, FORCE, party=rec["party"], bosses=[rec["target"]],
                                         name=name, party_members=rec["members"] or None)["results"][0]
            m1, m2, m3 = st.columns(3)
            m1.metric("선택 항목 비용", f"{ev['cost']:,}억", f"현금 {won(ev['cost'])}", delta_color="off")
            m2.metric("적용 후 헥사 환산", f"{ev['hexa_hwansan']:,}", f"{ev['hexa_hwansan'] - hh0:+,}")
            m3.metric("적용 후 배율", f"{after.get('ratio', '-')}%", after["verdict"])
            sel_plan = {**plan, "steps": chosen, "total_cost": ev["cost"], "final_hwansan": ev["hexa_hwansan"],
                        "reached": ev["hexa_hwansan"] >= first["target_hwansan"]}
            render_plan_cards([{"action": "plan_budget", "detail": {"best": k, "plans": {k: sel_plan},
                                                                    "hexa_hwansan": hh0,
                                                                    "target_hwansan": first["target_hwansan"]}}])
            buys = [s for s in chosen if s["type"] == "장비"]
            if buys:
                st.markdown("**구매표** — 다른 월드 매물이면 관세를 켜세요 (메이플포인트 10%)")
                df = pd.DataFrame([{"관세": tariff, "부위": s["slot"], "현재": s["what"].split(": ")[1].split(" → ")[0],
                                    "교체 매물": s["what"].split(" → ")[1], "월드": s.get("world"), "가위": s.get("scissors"),
                                    "가격(억)": s.get("price", s["cost"]),
                                    "현금(원)": dl.krw(s.get("price", s["cost"]))} for s in buys])
                ed = st.data_editor(df, hide_index=True, width="stretch", disabled=[c for c in df.columns if c != "관세"],
                                    key=f"buy_{pat}_{k}")
                tax = (ed["가격(억)"] * 0.1 * ed["관세"].astype(bool)).sum()
                total = ed["가격(억)"].sum()
                st.markdown(f"**필요 예산** 매물 {money(total)} + 관세 {money(tax)} = **{money(total + tax)}**")
                st.caption(f"시세 ±20% 범위 {won(total * 0.8)} ~ {won(total * 1.2)} · 1억 메소 = {dl.KRW_PER_EOK:,}원 가정 "
                           "(docs/03 §3.3, §3.4, §3.8)")
        st.markdown("**가성비 순위** — 지금 장비에서 1억당 배율 상승")
        ups = tools.find_upgrades(name, hh0, top_n=15, budget=budget or None)["results"]
        rows = []
        for u in ups:
            r_after = tools.check_boss_cut(hh0 + u["gain"], TIERS, FORCE, party=rec["party"], bosses=[rec["target"]],
                                           name=name, party_members=rec["members"] or None)["results"][0]
            d = (r_after.get("ratio") or 0) - (cut_now.get("ratio") or 0)
            rows.append({"아이콘": u.get("icon_new"), "부위": u["slot"], "교체 매물": u["new"], "가격(억)": u["cost"],
                         "현금(원)": u["cost_krw"],
                         "헥환 +": u["gain"], "배율 +%p": round(d, 2), "1억당 배율 +%p": round(d / max(u["cost"], 0.01), 3)})
        if rows:
            st.dataframe(pd.DataFrame(rows).sort_values("1억당 배율 +%p", ascending=False), hide_index=True,
                         width="stretch", column_config={"아이콘": st.column_config.ImageColumn("", width="small")})
        lst = dl.listings_for(tools._char(name)["group"])
        pick = st.selectbox("매물 툴팁 보기", ["선택"] + [f"{r.id} · {r.item_name} {r.starforce}성 · {r.price_eok:.1f}억"
                                                     for r in lst.itertuples()], key="listing_pick")
        if pick != "선택":
            import json as _json
            row = lst[lst["id"] == pick.split(" · ")[0]].iloc[0]
            render_item_detail([_json.loads(row["detail"])], "listing_item_detail")

with tab_boss:
    b = dl.bosses()
    names = dict(zip(b["모드"], b["모드이름"]))
    mode = st.selectbox("보스 모드", sorted(names), format_func=lambda m: f"{m}. {names[m]}")
    st.dataframe(b[b["모드"] == mode][["난이도", "보스", "H100", "포스종류", "요구포스", "포스확인", "최대인원", "표본수", "근거"]],
                 hide_index=True, width="stretch")
    st.caption("H100: 솔플 배율 100%에 필요한 헥사 환산 · 2026-11-14 메이플스카우터 보스컷 표본 17명 482건 · 포스확인 '추정'은 게임 확인 필요")

with tab_docs:
    for c in load_chunks():
        with st.expander(f"{c['doc']} §{c['title']}"):
            st.markdown(c["text"].split("\n", 1)[1] if "\n" in c["text"] else c["text"])

with tab_check:
    path = ROOT / "analysis" / "backtest_result.csv"
    summ = ROOT / "analysis" / "backtest_summary.json"
    if summ.exists():
        import json as _json
        s = _json.loads(summ.read_text(encoding="utf-8"))
        st.markdown("**판정 검증 (메이플스카우터 보스컷 표본, 사람 단위 교차검증)**")
        c1, c2, c3 = st.columns(3)
        c1.metric("표본", f"{s['samples']}건 · {s['people']}명")
        c2.metric("판정 일치율", f"{s['verdict_agree_pct']}%")
        c3.metric("배율 오차 중앙값", f"{s['median_abs_err_pct']}%")
        st.caption(s["method"])
        if path.exists():
            df = pd.read_csv(path, encoding="utf-8-sig")
            st.dataframe(df.groupby("boss").agg(표본=("person", "size"), 일치율=("agree", "mean"),
                                               오차중앙값=("abs_err_pct", "median")).reset_index()
                         .assign(일치율=lambda d: (d["일치율"] * 100).round(1)), hide_index=True, width="stretch")
    else:
        st.info("python analysis/backtest.py 를 실행하면 결과가 여기에 나옵니다.")

runs_box.metric("남은 실행 횟수", harness.MAX_RUNS_PER_SESSION - st.session_state.get("runs", 0))
