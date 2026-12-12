def test_rag_finds_criteria(index):
    cases = {"보스 판정 구간 배율": "1.3", "포스 부족 보정": "1.4", "리스트레인트 링 교체": "2.3", "관세": "3.4",
             "헥사 강화 조각 비용": "2.6", "보스 모드 목록": "1.5", "시세 수집 방법 OCR": "3.1"}
    for q, sec in cases.items():
        assert index.search(q, 1)[0]["section"] == sec, q


def test_chunk_count(index):
    assert len(index.chunks) == 24
