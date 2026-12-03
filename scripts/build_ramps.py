"""data/*.csv 에서 앱용 데이터(data/ramps.js, data/stations.js)를 만든다.

사용법: python3 scripts/build_ramps.py

- ramps.js   : 측정 대상 경사로 목록 (읽기 쉬운 위치 설명 포함)
- stations.js: 역 좌표와 역 주변 엘리베이터 위치(2020년 서울시 자료) — 지도 표시용
"""
import csv
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# 경사로 목록과 역 좌표 자료의 역 이름이 다른 경우
STATION_ALIAS = {("7", "이수"): ("7", "총신대입구")}


def norm(name):
    """'서울역(1)', '교대(법원.검찰청)' 같은 이름을 '서울', '교대'로 맞춘다."""
    name = re.sub(r"\(.*?\)", "", name).strip()
    return "서울" if name == "서울역" else name


def dist_m(a, b):
    return math.hypot((a[0] - b[0]) * 111_000, (a[1] - b[1]) * 88_000)


def describe(kind, loc):
    """서울교통공사 표기(구분, 위치)를 사람이 찾아갈 수 있는 설명으로 바꾼다."""
    loc = loc.strip()
    exits = re.fullmatch(r"#(\d+)(?:[-~](\d+))?(?:\((\w+)\))?", loc)
    exit_txt = None
    if exits:
        a, b, floor = exits.groups()
        exit_txt = f"{a}~{b}번 출구" if b else f"{a}번 출구"
        if floor:
            exit_txt += f" ({floor})"
    basement = re.fullmatch(r"B(\d+)(.*)", loc)

    if kind == "외부출입구":
        return f"{exit_txt} 입구의 경사로 (지상)" if exit_txt else f"{loc} 출입구 경사로 (지상)"
    if kind == "외부E/V":
        return (f"{exit_txt} 쪽 외부 엘리베이터 앞 경사로 (지상)" if exit_txt
                else f"{loc} 외부 엘리베이터 앞 경사로 (지상)")
    if kind == "대합실":
        if exit_txt:
            return f"대합실, {exit_txt} 방향 통로의 경사로"
        if basement:
            rest = basement.group(2).strip()
            return f"대합실 지하 {basement.group(1)}층" + (f" {rest}" if rest else "") + "의 경사로"
        return f"대합실, {loc} 부근 경사로"
    if kind == "승강장":
        if basement:
            rest = basement.group(2).strip()
            return f"승강장 지하 {basement.group(1)}층" + (f" {rest}" if rest else "") + "의 경사로"
        return f"승강장, {loc} 부근 경사로"
    if kind == "내부E/V":
        if exit_txt:
            return f"역 안 엘리베이터 앞 경사로 ({exit_txt} 쪽)"
        if loc in ("내부E/V", ""):
            return "역 안 엘리베이터 앞 경사로"
        return f"역 안 엘리베이터 앞 경사로 ({loc})"
    return f"{kind} {loc}"


def load_stations():
    coords = {}
    with open(DATA / "seoul_metro_stations_20250814.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            coords[(r["호선"], norm(r["역명"]))] = (float(r["위도"]), float(r["경도"]))

    elev = defaultdict(list)
    with open(DATA / "seoul_subway_elevator_nodes_2020.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            m = re.fullmatch(r"POINT\(([\d.]+) ([\d.]+)\)", r["노드 WKT"])
            if m:
                elev[norm(r["지하철역명"])].append((float(m.group(2)), float(m.group(1))))

    stations = {}
    for (line, name), c in coords.items():
        pts = [p for p in elev.get(name, []) if dist_m(p, c) < 700]
        stations[f"{line}호선|{name}"] = {
            "lat": round(c[0], 6), "lng": round(c[1], 6),
            "elevators": [[round(p[0], 6), round(p[1], 6)] for p in pts],
        }
    return coords, stations


def load_official():
    """서울교통공사 정보공개로 받은 값: {(호선, 역명, 구분, 위치): (상태, 경사%, 출처)}"""
    out = {}
    path = DATA / "official_slopes_seoul_metro.csv"
    if not path.exists():
        return out
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            status = {"있음": "ok", "경사로 없음": "none", "관리구간 외": "outside"}[r["공사답변"]]
            pct = float(r["경사(%)"]) if r["경사(%)"] else None
            out[(r["호선"], r["역명"], r["구분"], r["위치"])] = (status, pct, r["출처"])
    return out


def main():
    coords, stations = load_stations()
    official = load_official()
    ramps = []
    seen = Counter()
    no_coord = set()
    with open(DATA / "seoul_metro_ramps_20240331.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            base = f"SM-{row['호선']}-{row['역명']}-{row['구분']}-{row['위치']}"
            seen[base] += 1
            rid = base if seen[base] == 1 else f"{base}-{seen[base]}"
            key = STATION_ALIAS.get((row["호선"], row["역명"]), (row["호선"], norm(row["역명"])))
            if key not in coords:
                no_coord.add(key)
            ramps.append({
                "id": rid,
                "operator": "서울교통공사",
                "line": f"{row['호선']}호선",
                "station": row["역명"],
                "kind": row["구분"],
                "location": row["위치"],
                "desc": describe(row["구분"], row["위치"]),
                "stationKey": f"{key[0]}호선|{key[1]}",
                "designSlope": None,
                "source": "서울교통공사 휠체어경사로 설치 현황 (2024-03-31)",
            })
            off = official.get((row["호선"], row["역명"], row["구분"], row["위치"]))
            if off:
                ramps[-1].update({"officialStatus": off[0], "officialPct": off[1], "officialSource": off[2]})

    with open(DATA / "as_built_ramp_slopes.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ramps.append({
                "id": f"KR-{row['역명']}-{row['도면번호']}",
                "operator": "한국철도공사",
                "line": row["노선"],
                "station": row["역명"],
                "kind": "준공도면 표기",
                "location": row["위치"],
                "desc": f"{row['위치']} (준공도면 {row['도면번호']})",
                "stationKey": None,
                "designSlope": float(row["설계 기울기(%)"]),
                "source": f"준공도면 {row['도면번호']} ({row['도면명']})",
            })

    header = "// 자동 생성 파일: scripts/build_ramps.py 로 다시 만든다. 직접 수정하지 말 것.\n"
    (DATA / "ramps.js").write_text(
        header + "window.RAMPS = " + json.dumps(ramps, ensure_ascii=False, indent=0) + ";\n", encoding="utf-8")
    (DATA / "stations.js").write_text(
        header + "window.STATIONS = " + json.dumps(stations, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8")
    with_elev = sum(1 for s in stations.values() if s["elevators"])
    print(f"{sum(1 for r in ramps if 'officialStatus' in r)} ramps with official answers")
    print(f"{len(ramps)} ramps -> data/ramps.js")
    print(f"{len(stations)} stations ({with_elev} with elevator points) -> data/stations.js")
    if no_coord:
        print("WARNING: stations without coordinates:", sorted(no_coord))


if __name__ == "__main__":
    main()
