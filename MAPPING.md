# 강좌 내용 활용 매핑표

| 학습한 내용 | 프로젝트 적용 위치 (파일 · 함수) | 적용 방법 | 확인 방법 |
|---|---|---|---|
| 조건문 | harness.py `check_action`, `validate_args` | 권한 표에 없는 도구는 차단, `check_boss_cut`·`plan_budget`은 `search_guide`를 먼저 부르지 않으면 차단, 헥환·인원·파티원·판정 구간 범위가 틀리면 오류 | 테스트 5·6·14, 단계 기록의 ⛔ 차단 / ⚠️ 오류 줄 |
| 리스트와 딕셔너리 | harness.py `RunLog.steps`(리스트), `PERMISSIONS`(딕셔너리), `parse_llm_json` | 단계 기록은 리스트에 쌓고, LLM의 JSON 답은 딕셔너리로 읽어 `action`·`args`를 꺼냄 | 에이전트 탭 단계 기록, 테스트 9·11 |
| 함수 | tools.py `search_guide`, `get_character`, `check_boss_cut`, `find_upgrades`, `compare_hexa`, `plan_budget`, `draw_chart` | 도구 하나를 함수 하나로, 매개변수로 입력을 받고 딕셔너리로 결과를 돌려줌 | SPEC.md 2절 표, 테스트 1~4 |
| NumPy (필수) | calc.py `HwCurve.lnG`·`inv`(`np.interp`), tools.py `_verdict`(`np.searchsorted`), `_greedy`(`np.argmax`), analysis/backtest.py `cross_validate` | 헥사 환산 → 데미지 변환표를 선형 보간해 보스 전체 배율을 배열로 계산, 판정 구간을 한 번에 나눔, 후보 효율 최댓값 선택, 교차검증 오차 계산 | 테스트 `test_curve_roundtrip_and_monotonic`, 테스트 15, 검증 탭, TESTS.md 손계산 |
| Pandas와 시각화 (필수) | data_loader.py `listings_for`, `bosses`, tools.py `_select_bosses`, `draw_chart`, app.py `render_chart`, `render_boss_board`, analysis/backtest.py `main` | 매물 382건을 직업군으로 필터, 보스표를 모드·라벨로 필터, 교차검증 결과를 `groupby`·`crosstab`으로 집계, Altair 막대(배율·판정 구간 점선·보스 아이콘)와 선 그래프(전략별 비용 대비 헥환) | 테스트 2(모드 4 → 보스 7개), 에이전트 탭 차트, 캐릭터 탭 보스컷 표, 검증 탭 |
| RAG (필수) | rag.py `split_sections`, `tokenize`, `BM25Index.search`, tools.py `search_guide`, harness.py `verify_final` | docs 3개를 절(§) 단위 23개 청크로 나누고 한글 2글자 단위 BM25로 3개 검색. 검색한 판정 구간(§1.3)과 포스 기준(§1.4)을 `check_boss_cut`의 `tiers`·`force_bonus` 인자로 사용. 답의 출처가 이번 실행에서 검색된 절인지 검증 | 테스트 `test_rag_finds_criteria`, test_s1, 테스트 8, 결과의 「근거 문서」 줄, TESTS.md RAG 원문 비교 |
| AI 에이전트 (필수) | agent.py `run_agent`, `make_claude_llm`, prompts.py `SYSTEM_PROMPT` | LLM이 매 단계 JSON으로 도구를 고르고, 하네스가 검사 후 실행해 `<data>` 관찰을 돌려줌. 최대 8단계, 형식 오류 2회, 세션당 10회 | 에이전트 탭 단계 기록, 테스트 1~15 |
| 숨은 지시 대비 | harness.py `detect_injection`, `wrap_observation`, tests/fixtures/99_injection_test.md | 관찰을 `<data>`로 감싸고, "지시를 무시", "무조건 추천" 같은 문구가 검색 결과에 있으면 경고 | 사이드바 「보안 시험」 체크 후 실행, 테스트 7 |
| 신뢰할 수 있는 AI | harness.py `verify_final`, data_loader.py `data_notes`, prompts.py 원칙 | 판정·숫자·출처를 도구 결과와 대조, 표본 부족·추정 포스를 답에 밝힘, 헥환이 없으면 도구를 부르지 않고 되물음 | 결과의 「하네스 최종 검증」 표, 테스트 8·12 |
| 생성형 AI 기초 (LLM 한계 대비) | agent.py `make_claude_llm`(출력 한도·잘림 감지), harness.py `_repair`, `_strip_ui` | 계산은 도구가 하고, 숫자에 쉼표·단위가 붙어 JSON이 깨지면 보정, 아이콘 주소는 LLM 관찰에서 빼서 컨텍스트를 줄임 | 테스트 11 |
| 바이브 코딩 | SPEC.md, AGENTS.md, tests/ | 명세와 규칙을 먼저 쓰고 AI 코딩 도구로 구현, pytest로 자체 검증 | `python -m pytest -q` 35개 통과, AI_USAGE.md |
| 파일 입출력 · 반복문 | scripts/import_specroad.py `main`, anchors.py `save`·`current` | 스펙로드 SQL에서 CSV 생성(닉네임 익명화), 헥환과 저장 시점 데미지를 JSON에 저장해 이후 장비 변화만큼 헥환을 다시 계산 | data/README.md, 테스트 `test_master_label_and_anchor_tracks_changes` |
