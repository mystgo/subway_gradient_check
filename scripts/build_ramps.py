"""data/*.csv 에서 앱용 측정 대상 목록(data/ramps.js)을 만든다.

사용법: python3 scripts/build_ramps.py
"""
import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def main():
    ramps = []
    seen = Counter()
    with open(DATA / "seoul_metro_ramps_20240331.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            base = f"SM-{row['호선']}-{row['역명']}-{row['구분']}-{row['위치']}"
            seen[base] += 1
            rid = base if seen[base] == 1 else f"{base}-{seen[base]}"
            ramps.append({
                "id": rid,
                "operator": "서울교통공사",
                "line": f"{row['호선']}호선",
                "station": row["역명"],
                "kind": row["구분"],
                "location": row["위치"],
                "designSlope": None,
                "source": "서울교통공사 휠체어경사로 설치 현황 (2024-03-31)",
            })

    with open(DATA / "as_built_ramp_slopes.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ramps.append({
                "id": f"KR-{row['역명']}-{row['도면번호']}",
                "operator": "한국철도공사",
                "line": row["노선"],
                "station": row["역명"],
                "kind": "준공도면 표기",
                "location": row["위치"],
                "designSlope": float(row["설계 기울기(%)"]),
                "source": f"준공도면 {row['도면번호']} ({row['도면명']})",
            })

    out = DATA / "ramps.js"
    out.write_text(
        "// 자동 생성 파일: scripts/build_ramps.py 로 다시 만든다. 직접 수정하지 말 것.\n"
        "window.RAMPS = " + json.dumps(ramps, ensure_ascii=False, indent=0) + ";\n",
        encoding="utf-8",
    )
    print(f"{len(ramps)} ramps -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
