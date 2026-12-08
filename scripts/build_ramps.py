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


# 공개 목록(2024)과 공사 표(2022)가 같은 경사로를 다르게 적은 경우: 공개 목록 표기 -> 공사 표 표기들
# 공사 표가 더 자세하므로 공사 표 쪽을 쓰고, 공개 목록 쪽은 목록에서 뺀다.
PUBLIC_SUPERSEDED = {
    ("1", "종로5가", "대합실", "화장실"): ["남자화장실", "여자화장실"],
    ("2", "당산", "내부E/V", "내부E/V"): ["내부E/V(내선)", "내부E/V(외선)"],
    ("2", "봉천", "대합실", "화장실"): ["화장실(좌)", "화장실(우)"],
    ("2", "서울대입구", "대합실", "#5"): ["#5(하단)", "#5(상단)"],
    ("2", "시청", "대합실", "환승통로"): ["지하 2층 상선 환승통로", "지하 2층 하선 E/S 환승통로"],
    ("2", "을지로3가", "대합실", "환승통로"): ["환승통로(내선)", "환승통로(외선)"],
    ("2", "잠실", "승강장", "06월 03일"): ["6-3"],              # 공개 CSV에서 엑셀이 "6-3"을 날짜로 바꾼 것
    ("2", "잠실", "승강장", "내부계단"): ["내부계단(1)", "내부계단(2)", "내부계단(3)"],
    ("2", "한양대", "대합실", "주민통로"): ["주민통로(왕십리측)", "주민통로(뚝섬측)"],
    ("4", "서울", "대합실", "환승통로"): ["환승통로(#9-1번 출구 측)", "환승통로(#10번 출구 측)"],
    ("5", "행당", "외부E/V", "#3"): ["#3(우측)", "#3(좌측)"],
    ("6", "공덕", "승강장", "B2(상,하)"): ["B2 환승통로(상선)", "B2 환승통로(하선)"],
    ("6", "버티고개", "대합실", "B2 E/V앞"): ["B2 E/V앞 (전면유효폭 2.9×2.5)"],
    ("6", "새절", "외부E/V", "#1"): ["#1 (전면유효폭 2.9×1.2)"],
    ("6", "역촌", "외부E/V", "#4"): ["#4 (전면유효폭 2.7×1.5)"],
    ("6", "합정", "외부E/V", "#6"): ["#6 (전면유효폭 2.1×3.0)"],
    ("6", "효창공원앞", "대합실", "B2 E/V앞"): ["B2 E/V앞 (전면유효폭 2.2×2.1)"],
    ("7", "논현", "외부E/V", "#10"): ["#10(기존 #8출구)"],
    ("7", "논현", "외부출입구", "#6"): ["#6(기존 #4출구)"],
    ("7", "천왕", "외부출입구", "#2"): ["#2,#3(위치수정)"],
}

STATUS = {"있음": "ok", "경사로 없음": "none", "관리구간 외": "outside", "외부관리": "outside",
          "별관관리": "outside", "공사중": "construction", "자료 없음": "nodata"}


def load_official():
    """공사 자료(공개용: 상태와 % 값)를 경사로별로 묶는다. 한 경사로가 여러 구간이면 가장 가파른 값으로 판정."""
    groups = {}
    with open(DATA / "official_slopes_seoul_metro.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = (r["호선"], r["역명"], r["구분"], r["위치"])
            g = groups.setdefault(key, {"segments": [], "statuses": [], "check": "", "source": r["출처"]})
            g["statuses"].append(STATUS[r["공사답변"]])
            if r["경사(%)"]:
                g["segments"].append(round(float(r["경사(%)"]), 2))
            if r["확인필요"]:
                g["check"] = r["확인필요"]
    out = {}
    for key, g in groups.items():
        st = "ok" if g["segments"] else g["statuses"][0]
        out[key] = {
            "officialStatus": st,
            "officialPct": max(g["segments"]) if g["segments"] else None,
            "officialSegments": g["segments"] if len(g["segments"]) > 1 else None,
            "officialCheck": g["check"] or None,
            "officialSource": g["source"],
        }
    return out


def load_exits(stations):
    """OSM 지하철 출구(번호·좌표)를 가장 가까운 역(450m 이내)에 붙인다: {역 이름: {출구번호: (lat, lng)}}
    출구 자료에는 역 이름이 없어 거리로 연결한다. © OpenStreetMap contributors (ODbL)"""
    path = DATA / "osm_subway_entrances_seoul.csv"
    if not path.exists():
        return {}
    pos = defaultdict(list)
    for k, v in stations.items():
        pos[k.split("|")[1]].append((v["lat"], v["lng"]))
    out = defaultdict(dict)
    with open(path, encoding="utf-8") as f:
        for e in csv.DictReader(f):
            p = (float(e["lat"]), float(e["lng"]))
            dist, name = min((min(dist_m(p, q) for q in qs), n) for n, qs in pos.items())
            if dist >= 450:
                continue
            prev = out[name].get(e["ref"])
            if prev is None or dist < prev[2]:        # 같은 번호가 여럿이면 역에 가까운 쪽
                out[name][e["ref"]] = (round(p[0], 6), round(p[1], 6), dist)
    return out


def exit_ref(location):
    """'#3', '#3~4', '#10(기존 #8출구)', '#1, 2번 출구측 경사로' -> '3', '3', '10', '1'"""
    m = re.match(r"\s*#\s*(\d+(?:-\d+)?)", location)
    return m.group(1) if m else None


def seoul_ramp(line, station, kind, location, coords, no_coord, source):
    key = STATION_ALIAS.get((line, station), (line, norm(station)))
    if key not in coords:
        no_coord.add(key)
    return {
        "id": f"SM-{line}-{station}-{kind}-{location}",
        "operator": "서울교통공사",
        "line": f"{line}호선",
        "station": station,
        "kind": kind,
        "location": location,
        "desc": describe(kind, location),
        "stationKey": f"{key[0]}호선|{key[1]}",
        "designSlope": None,
        "source": source,
    }


def main():
    coords, stations = load_stations()
    official = load_official()
    exits = load_exits(stations)
    ramps = []
    no_coord = set()

    # 1) 공사 표(2022.08, 시범 19곳은 2026-12 답변)가 기본 목록
    for (line, station, kind, location), off in official.items():
        r = seoul_ramp(line, station, kind, location, coords, no_coord, "서울교통공사 경사로 세부현황")
        r.update(off)
        ramps.append(r)

    # 2) 공개 목록(2024)에만 있는 경사로: 공사 표에 다르게 적힌 것은 빼고, 나머지는 "공사 자료에 없음"으로 남긴다
    added_public = 0
    with open(DATA / "seoul_metro_ramps_20240331.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = (row["호선"], row["역명"], row["구분"], row["위치"])
            if key in official or key in PUBLIC_SUPERSEDED:
                continue
            r = seoul_ramp(*key, coords, no_coord, "서울교통공사 휠체어경사로 설치 현황 (2024-03-31)")
            r.update({"officialStatus": "notlisted"})
            if all(x["id"] != r["id"] for x in ramps):
                ramps.append(r); added_public += 1
    print(f"{len(official)} ramps from official table, {added_public} kept from the public list only")

    # 3) 외부 경사로는 출구 좌표를 붙인다 (지도에서 경사로 위치로 이동할 때 사용)
    placed = 0
    for r in ramps:
        if r["kind"] in ("외부출입구", "외부E/V"):
            ref = exit_ref(r["location"])
            name = r["stationKey"].split("|")[1]
            hit = exits.get(name, {}).get(ref) if ref else None
            if hit:
                r.update({"exitRef": ref, "exitLat": hit[0], "exitLng": hit[1]})
                placed += 1
    print(f"{placed} exterior ramps placed at their exit (OSM)")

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
    print(f"{len(ramps)} ramps -> data/ramps.js")
    print(f"{len(stations)} stations ({with_elev} with elevator points) -> data/stations.js")
    if no_coord:
        print("WARNING: stations without coordinates:", sorted(no_coord))


if __name__ == "__main__":
    main()
