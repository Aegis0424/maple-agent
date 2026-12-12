import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import character

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("사용법: python scripts/fetch_snapshot.py <본인 닉네임>")
    key = os.environ.get("NEXON_API_KEY")
    if not key:
        sys.exit("NEXON_API_KEY 환경변수가 필요합니다")
    raw = character.fetch_raw(sys.argv[1], key)
    path = character.save_snapshot(raw)
    ch = character.parse(raw)
    print(f"저장: {path}")
    print(f"{ch['name']} {ch['job']} Lv{ch['level']} 프리셋 {ch['preset']} 장비 {len(ch['items'])}개 헥사 코어 {len(ch['hexa_cores'])}개")
