# 메이플보스 가이드 에이전트

내 헥사 환산으로 목표 보스를 갈 수 있는지 판정하고, 못 가면 예산 안에서 장비 교체와 헥사 강화를 섞어 가장 싸게 맞추는 순서를 알려 주는 Streamlit 에이전트입니다.

- 앱 주소: https://maple-agent-dalkcpkcpnlzfxjcapyyhz.streamlit.app
- 조 번호: 12조

## 사용 방법

1. 사이드바에 닉네임을 넣고, 메이플스카우터에서 확인한 헥사 환산을 입력한 뒤 「헥환 저장」을 누릅니다. 다음부터는 저장한 값에 장비 변화가 자동으로 반영됩니다.
2. 에이전트 탭에 질문을 입력합니다. 예:
   - 데카링 솔플 갈 수 있어?
   - 카칼 솔플 가능까지 300억으로 뭐부터 바꿔?
   - 하드 카링 3인인데 파티원 헥환이 95000, 80000이야. 우리 갈 수 있어?
3. 캐릭터 탭에서 스탯창·보스컷·장비창을, 템세팅 추천 탭에서 추천안 비교와 구매표를 볼 수 있습니다.

## 구조

| 파일 | 역할 |
|---|---|
| `app.py` | 화면 (에이전트 / 캐릭터 / 템세팅 추천 / 보스 기준표 / 기준 문서 / 검증) |
| `agent.py` | LLM이 매 단계 JSON으로 도구를 고르는 반복 (최대 8단계) |
| `harness.py` | 권한 표, 입력 검사, 문서 검색 선행 강제, 숨은 지시 탐지, 최종 답 검증 |
| `tools.py` | 도구 7개, 보스 세팅 프리셋 선택, 추천 계산 |
| `calc.py` | 데미지 공식, 헥환-데미지 변환표, 포스 보정, 하이퍼·어빌·유니온 효과, 마스터라벨 |
| `character.py` | NEXON Open API 조회, 실패 시 `data/snapshots/` 스냅샷 |
| `anchors.py` | 헥사 환산 저장과 이후 변화 반영 |
| `rag.py` | BM25 검색 (한글 2글자 분할, 절 단위 청크) |
| `docs/` | 판정 기준 01, 추천 규칙 02, 시세 정책 03 |
| `data/` | 보스 H100, 변환표, 매물, 헥사 단계, 세트 효과, 표본 (data/README.md) |
| `analysis/backtest.py` | 사람 단위 교차검증 |
| `scripts/` | 스펙로드 데이터 가져오기, 본인 캐릭터 스냅샷 받기 |

명세는 SPEC.md, 규칙과 검증은 AGENTS.md, 매핑표는 MAPPING.md, 테스트 기록은 TESTS.md, AI 활용 내역은 AI_USAGE.md에 있습니다.

## 실행

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .streamlit\secrets.toml.example .streamlit\secrets.toml   # 키 입력
python -m pytest -q
streamlit run app.py
```

본인 캐릭터 스냅샷 받기 (시연 중 API 장애 대비):

```powershell
$env:NEXON_API_KEY="test_..."
python scripts\fetch_snapshot.py 본인닉네임
```

## 데이터 출처

| 자료 | 출처 | 저장소 포함 |
|---|---|---|
| 캐릭터 정보 | Data based on NEXON Open API | 본인 캐릭터 스냅샷만. 다른 사람 조회 결과는 저장하지 않음 |
| 경매장 매물 382건 | 조원이 2026-11-30에 경매장 화면을 직접 캡처 → OCR로 읽어 CSV 정리 → 스펙로드 PostgreSQL 매물 테이블로 구축 → 직업군별 변환 | 포함 |
| 보스 H100·표본·헥환 변환표·헥사 단계표 | 조원이 메이플스카우터·환산주스탯 화면에서 모은 표본을 회귀·평균한 결과 (스펙로드 저장소) | 가공한 숫자만 포함. 원본 화면 캡처·내보내기 파일·닉네임은 올리지 않음(표본은 P01 같은 번호). 메이플스카우터의 재배포 허용 여부는 확인하지 못했다 |
| 장비 아이콘 | NEXON Open API 응답의 이미지 주소 | 주소만 사용, 이미지 파일 없음 |
| 기준 문서 | 조원 작성 | 포함 |

## 공개 전 점검표

- [ ] `.streamlit/secrets.toml`, `.env`가 저장소에 없고 `.gitignore`에 있다 (`git status`로 확인)
- [ ] 코드·문서·캡처에 API 키, 학번, 연락처가 없다
- [ ] `data/snapshots/`에는 본인 캐릭터와 가상 예시 캐릭터만 있다
- [ ] `data/boss_cut_samples.csv`에 닉네임이 없다 (person 열이 P01 형식)
- [ ] 게임 이미지 파일과 외부 사이트 이미지 주소가 없다 (보스·솔 에르다 아이콘은 쓰지 않음)
- [ ] 스카우터 가공값을 공개하지 않기로 하면 비공개 데이터 저장소로 옮겼다 (아래)

### 데이터를 비공개 저장소로 옮길 때 (A 방식)

1. `Aegis0424/maple-boss-data` 같은 비공개 저장소를 만들고 `boss_cuts.csv`, `boss_cut_samples.csv`, `hw_curve.csv`, `hexa_steps.csv`를 올립니다.
2. 이 저장소의 `data/`에서 그 파일들을 지우고 `.gitignore`에 추가합니다.
3. GitHub에서 그 저장소만 읽을 수 있는 fine-grained 토큰(Contents 읽기 전용)을 만듭니다.
4. Streamlit Secrets에 `DATA_REPO = "Aegis0424/maple-boss-data"`, `GITHUB_TOKEN = "..."`를 넣습니다. 앱은 파일이 없으면 그 저장소에서 받아 씁니다(data_loader.py `_path`).
