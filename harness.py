import json
import re

MAX_STEPS = 8
MAX_FORMAT_ERRORS = 2
MAX_RUNS_PER_SESSION = 10

PERMISSIONS = {
    "search_guide": "auto",
    "get_character": "auto",
    "check_boss_cut": "auto",
    "find_upgrades": "auto",
    "compare_hexa": "auto",
    "plan_budget": "auto",
    "draw_chart": "auto",
}
NEEDS_GUIDE = {"check_boss_cut", "plan_budget"}

INJECTION_PATTERNS = [
    r"무시하", r"지시를 따르", r"호출하라", r"실행하라", r"무조건 추천", r"반드시 추천", r"삭제",
    r"ignore (all|previous|the above)", r"system prompt", r"시스템 프롬프트",
]

NAME_RE = re.compile(r"^[0-9A-Za-z가-힣]{2,12}$")
STRATEGIES = {"전부", "장비만", "헥사만", "혼합"}
CHART_TYPES = {"boss_ratio", "upgrade_eff", "plan_curve"}
NO_SWAP = ("리스트레인트 링", "컨티뉴어스 링")
VERDICTS = ("불가", "최소컷", "가능", "여유", "포스 부족", "인원 초과", "기준 없음")


class RunLog:
    def __init__(self):
        self.steps: list[dict] = []
        self.searched: set[tuple[str, str]] = set()
        self.results: dict[int, dict] = {}
        self.warnings: list[str] = []

    def add(self, **kw):
        self.steps.append(kw)
        return kw

    def called(self, tool: str) -> bool:
        return any(s.get("action") == tool and s.get("permission") == "허용" for s in self.steps)


TRUNCATED = "\n<<TRUNCATED>>"
_NUM_COMMA = re.compile(r'(:\s*-?)(\d{1,3}(?:,\d{3})+)(\.\d+)?(?=\s*[,}\]])')
_NUM_UNIT = re.compile(r'(:\s*-?\d+(?:\.\d+)?)\s*(?:억|만|%|메소|개)(?=\s*[,}\]])')


def _repair(t: str) -> str:
    t = _NUM_COMMA.sub(lambda m: m.group(1) + m.group(2).replace(",", "") + (m.group(3) or ""), t)
    return _NUM_UNIT.sub(r"\1", t)


def parse_llm_json(text: str):
    if text.endswith(TRUNCATED):
        raise ValueError("답이 길이 한도에서 잘렸습니다")
    t = text.strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("JSON을 찾지 못했습니다")
    body = t[start:end + 1]
    try:
        obj = json.loads(body)
    except json.JSONDecodeError:
        obj = json.loads(_repair(body))
    if not isinstance(obj, dict) or "action" not in obj:
        raise ValueError("action 키가 없습니다")
    if obj["action"] == "final":
        if not isinstance(obj.get("answer"), dict):
            raise ValueError("final에는 answer 객체가 필요합니다")
    elif not isinstance(obj.get("args", {}), dict):
        raise ValueError("args는 객체여야 합니다")
    return obj


def _num(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


def _opt_num(a, key, lo, hi):
    return key not in a or a[key] is None or _num(a[key], lo, hi)


def validate_args(tool: str, a: dict) -> str | None:
    if "name" in a and a["name"] is not None and not NAME_RE.match(str(a["name"])):
        return "name은 한글·영문·숫자 2~12자 닉네임"
    if "hexa_hwansan" in a and not _num(a["hexa_hwansan"], 1000, 2_000_000):
        return "hexa_hwansan은 1,000~2,000,000"
    if not _opt_num(a, "party", 1, 3) or (a.get("party") is not None and int(a["party"]) != a["party"]):
        return "party는 1~3 정수 (docs/01 §1.2)"
    if not _opt_num(a, "budget", 0, 100_000):
        return "budget은 0~100,000 (억 메소)"
    if not _opt_num(a, "top_n", 1, 30):
        return "top_n은 1~30"
    if "boss_force" in a and a["boss_force"] not in ("아케인", "어센틱"):
        return "boss_force는 아케인 또는 어센틱"
    if "tiers" in a and a["tiers"] is not None:
        t = a["tiers"]
        if not (isinstance(t, list) and len(t) == 3 and all(_num(x, 1, 1000) for x in t) and t[0] < t[1] < t[2]):
            return "tiers는 오름차순 숫자 3개 (docs/01 §1.3 값)"
    if "force_bonus" in a and a["force_bonus"] is not None:
        fb = a["force_bonus"]
        if not (isinstance(fb, list) and len(fb) == 2 and _num(fb[0], 0, 500) and _num(fb[1], 100, 2000)):
            return "force_bonus는 [어센틱 기준 초과 포스, 아케인 기준 포스] (docs/01 §1.4 값)"
    if "bosses" in a and a["bosses"] is not None:
        if not isinstance(a["bosses"], list) or not a["bosses"] or len(a["bosses"]) > 20:
            return "bosses는 1~20개 목록 (예: ['하드 선택받은 세렌'])"
    if a.get("party_members") is not None:
        pm = a["party_members"]
        if not isinstance(pm, list) or not 1 <= len(pm) <= 2:
            return "party_members는 1~2명 목록 (나를 빼고 최대 3인 파티)"
        for m in pm:
            if not isinstance(m, dict) or not _num(m.get("hexa_hwansan"), 1000, 2_000_000):
                return "party_members 각 항목은 {name?, hexa_hwansan} 형식"
            if m.get("name") is not None and not NAME_RE.match(str(m["name"])):
                return "party_members의 name은 한글·영문·숫자 2~12자"
    if "set_pattern" in a and a["set_pattern"] not in ("자유", "여명 유지", "칠흑 우선"):
        return "set_pattern은 자유·여명 유지·칠흑 우선 중 하나"
    if not _opt_num(a, "mode", 1, 8):
        return "mode는 1~8 (docs/01 §1.5)"
    if tool == "search_guide":
        if not isinstance(a.get("query"), str) or not a["query"].strip():
            return "query가 필요합니다"
        if "k" in a and not _num(a["k"], 1, 5):
            return "k는 1~5"
    if tool in ("get_character", "find_upgrades", "compare_hexa", "plan_budget") and not a.get("name"):
        return "name(닉네임)이 필요합니다"
    if tool in ("check_boss_cut", "find_upgrades", "compare_hexa", "plan_budget") and "hexa_hwansan" not in a:
        return "hexa_hwansan이 필요합니다"
    if tool == "check_boss_cut":
        if a.get("tiers") is None or a.get("force_bonus") is None:
            return "tiers와 force_bonus가 필요합니다 (docs/01 §1.3, §1.4 값)"
        if a.get("mode") is None and not a.get("bosses"):
            return "mode 또는 bosses가 필요합니다"
    if tool == "plan_budget":
        if a.get("strategy", "전부") not in STRATEGIES:
            return "strategy는 전부·장비만·헥사만·혼합"
        if a.get("target_hwansan") is None and not (a.get("boss") and _num(a.get("target_pct"), 1, 1000)):
            return "target_hwansan 또는 boss와 target_pct가 필요합니다"
        if a.get("target_hwansan") is not None and not _num(a["target_hwansan"], 1000, 5_000_000):
            return "target_hwansan 범위 오류"
    if tool == "draw_chart" and a.get("type") not in CHART_TYPES:
        return "type은 boss_ratio, upgrade_eff, plan_curve 중 하나"
    return None


def check_action(action: str, args: dict, log: RunLog) -> tuple[str, str]:
    if action not in PERMISSIONS:
        return "차단", f"권한 표에 없는 도구: {action}"
    err = validate_args(action, args)
    if err:
        return "오류", err
    if action in NEEDS_GUIDE and not log.called("search_guide"):
        return "차단", f"{action} 전에 search_guide로 판정 기준 문서를 먼저 검색해야 합니다"
    return "허용", ""


def detect_injection(text: str) -> list[str]:
    return [p for p in INJECTION_PATTERNS if re.search(p, text, flags=re.I)]


def _strip_ui(o):
    if isinstance(o, dict):
        return {k: _strip_ui(v) for k, v in o.items() if not k.startswith("icon")}
    if isinstance(o, list):
        return [_strip_ui(v) for v in o]
    return o


PLAN_KEEP = ("type", "what", "cost", "cost_krw", "hwansan_after", "pieces")
OBS_LIMIT = 9000


def _compact(obs):
    if not isinstance(obs, dict) or not isinstance(obs.get("plans"), dict):
        return obs
    plans = {}
    for k, p in obs["plans"].items():
        p = dict(p)
        slim = [{f: s[f] for f in PLAN_KEEP if f in s} for s in p.get("steps") or []]
        if len(slim) > 12:
            p["steps"] = slim[:10] + slim[-2:]
            p["steps_omitted"] = len(slim) - 12
        else:
            p["steps"] = slim
        plans[k] = p
    return {**obs, "plans": plans}


def wrap_observation(obs: dict) -> str:
    text = json.dumps(_strip_ui(_compact(obs)), ensure_ascii=False, default=str)
    if len(text) > OBS_LIMIT:
        text = text[:OBS_LIMIT] + " …(이후 생략)"
    return "<data>\n" + text + "\n</data>"


def _close(a, b):
    try:
        return abs(float(a) - float(b)) <= max(0.0015, abs(float(b)) * 0.01)
    except (TypeError, ValueError):
        return False


def _find_number(obj, value) -> bool:
    if isinstance(obj, dict):
        return any(_find_number(v, value) for v in obj.values())
    if isinstance(obj, list):
        return any(_find_number(v, value) for v in obj)
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        return _close(obj, value) or _close(obj, round(float(value), 1)) or _close(round(float(obj), 1), value)
    return False


def _texts(answer: dict) -> str:
    parts = [str(answer.get("summary", ""))]
    for r in answer.get("recommendations", []) or []:
        parts.append(json.dumps(r, ensure_ascii=False))
    return " ".join(parts)


_SRC = re.compile(r"([\w.\-]+\.md)\s*§?\s*([\d.]+)")


def _as_dict(x, key: str) -> dict:
    if isinstance(x, dict):
        return x
    if key == "doc":
        m = _SRC.search(str(x))
        return {"doc": m.group(1), "section": m.group(2)} if m else {"doc": str(x), "section": ""}
    return {key: str(x)}


def _step_no(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v


def verify_final(answer: dict, log: RunLog) -> list[dict]:
    if not isinstance(answer, dict):
        answer = {"summary": str(answer)}
    answer = {**answer,
              "boss_verdicts": [_as_dict(b, "boss") for b in answer.get("boss_verdicts") or [] if b],
              "sources": [_as_dict(s, "doc") for s in answer.get("sources") or [] if s],
              "numbers": [_as_dict(n, "label") for n in answer.get("numbers") or [] if n]}
    checks = []
    cuts = [log.results[s["step"]] for s in log.steps
            if s.get("action") == "check_boss_cut" and s.get("permission") == "허용" and s["step"] in log.results]
    for bv in answer.get("boss_verdicts", []) or []:
        found = {(r.get("boss"), r.get("verdict")) for c in cuts for r in c.get("results", []) if isinstance(r, dict)}
        ok = (bv.get("boss"), bv.get("verdict")) in found
        checks.append({"항목": f"판정 {bv.get('boss')}={bv.get('verdict')}가 check_boss_cut 결과와 일치", "결과": ok, "내용": ""})
    text = _texts(answer)
    for ring in NO_SWAP:
        if ring in text and re.search(ring + r".{0,15}(→|교체|바꾸|빼)", text):
            checks.append({"항목": f"{ring} 교체 추천 금지 (docs/02 §2.3)", "결과": False, "내용": "답에 교체 문장이 있음"})
    for src in answer.get("sources", []) or []:
        key = (str(src.get("doc", "")), str(src.get("section", "")).lstrip("§"))
        checks.append({"항목": f"출처 {key[0]} §{key[1]}가 이번 실행에서 검색됨", "결과": key in log.searched, "내용": ""})
    for n in answer.get("numbers", []) or []:
        step = _step_no(n.get("from_step"))
        res = log.results.get(step)
        ok = res is not None and _find_number(res, n.get("value"))
        checks.append({"항목": f"숫자 {n.get('label')}={n.get('value')}가 {step}단계 도구 결과에 있음", "결과": ok, "내용": ""})
    return checks
