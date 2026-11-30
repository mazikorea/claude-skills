#!/usr/bin/env python3
"""마이리얼트립 공식 MCP(인증 불필요)로 숙소를 넓게 훑어 '세금포함 총액' 기준 최저가 순으로 정렬한다.

- 표준 라이브러리만 사용. 예약·결제·로그인은 하지 않고 검색 결과와 링크만 출력한다.
- searchStays 는 정렬 파라미터가 없어(order 무시됨) size=100 으로 받아 클라이언트에서 정렬한다.
- 가격은 조회 시점 스냅샷이다. 결제 직전 최종가는 반드시 예약 페이지에서 다시 확인한다.

예)
  python3 -I mrt_stays.py --keyword "부산 해운대" --in 2026-12-12 --out 2026-12-13 --adults 2 \
      --min-rating 4.0 --max-total 150000 --detail 5
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.error
import urllib.request

ENDPOINT = "https://mcp-servers.myrealtrip.com/mcp"
DORM = re.compile(r"도미토리|dorm|캡슐|백패커|호스텔|hostel|게스트하우스", re.I)
ROOM_DORM = re.compile(r"도미토리|dorm|1인기준|캡슐", re.I)
_id = 0


def call(name, args, timeout=60):
    global _id
    _id += 1
    body = json.dumps({"jsonrpc": "2.0", "id": _id, "method": "tools/call",
                       "params": {"name": name, "arguments": args}}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, headers={
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream"})
    for wait in (0, 15, 40, 75):  # 429(요청 과다)는 간격을 크게 늘려 재시도
        time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or wait == 75:
                raise
    time.sleep(3)  # 연속 호출 간격(짧으면 429가 연달아 발생)
    if "error" in data:
        raise RuntimeError(data["error"])
    return data["result"]


def won(text):
    """'세금포함 183,800원/박' / '167,091원/박' → 정수. 없으면 None."""
    if not text:
        return None
    m = re.search(r"([0-9][0-9,]*)\s*원", text)
    return int(m.group(1).replace(",", "")) if m else None


def reviews(text):
    return int(re.sub(r"[^0-9]", "", text or "") or 0)


def fetch_all(a, nights):
    args = {"keyword": a.keyword, "checkIn": a.checkin, "checkOut": a.checkout,
            "adultCount": a.adults, "childCount": a.children,
            "isDomestic": not a.overseas, "size": 100}
    if a.stars:
        args["starRating"] = a.stars
    if a.types:
        args["stayTypes"] = a.types.split(",")
    if a.services:
        args["services"] = a.services.split(",")
    rows, total = [], None
    for page in range(1, a.pages + 1):
        args["page"] = page
        sc = call("searchStays", args).get("structuredContent", {})
        total = sc.get("pagination", {}).get("totalCount", total)
        for s in sc.get("stays", []):
            per_night = won(s.get("price"))
            per_night_tax = won(s.get("additionalPrice")) or per_night
            if per_night is None:
                continue  # 가격 없음(매진·조회불가)
            rows.append({
                "gid": s["gid"], "name": s["name"], "desc": s.get("description", ""),
                "night": per_night, "night_tax": per_night_tax,
                "total": per_night_tax * nights,
                "rating": s.get("rating") or 0, "reviews": reviews(s.get("reviewCount")),
                "free_cancel": "무료취소" in (s.get("tags") or []),
                "url": f"https://accommodation.myrealtrip.com/union/products/{s['gid']}"
                       f"?checkIn={a.checkin}&checkOut={a.checkout}"
                       f"&adultCount={a.adults}&childCount={a.children}",
            })
        if not sc.get("pagination", {}).get("hasNextPage"):
            break
    return rows, total


def haversine_km(lat1, lon1, lat2, lon2):
    import math
    p = math.radians
    x = math.sin((p(lat2) - p(lat1)) / 2) ** 2 + math.cos(p(lat1)) * math.cos(p(lat2)) * math.sin((p(lon2) - p(lon1)) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(x))


def locate(a, gid):
    """getStayDetail 의 위경도. 검색어가 구(區) 단위라 동네(역 반경) 판정에 쓴다."""
    res = call("getStayDetail", {"gid": gid, "checkIn": a.checkin, "checkOut": a.checkout,
                                 "adultCount": a.adults, "childCount": a.children})
    t = json.loads(res["content"][0]["text"])
    loc = t.get("location") or {}
    return loc.get("latitude"), loc.get("longitude")


def room_summary(a, gid):  # 객실 totalPrice = 전체 숙박 총액(세금포함)
    """getStayDetail → 가장 싼 객실 / 가장 싼 무료취소 객실."""
    res = call("getStayDetail", {"gid": gid, "checkIn": a.checkin, "checkOut": a.checkout,
                                 "adultCount": a.adults, "childCount": a.children})
    t = json.loads(res["content"][0]["text"])
    if t.get("noRoomsAvailable"):
        return None, None
    rooms = []
    for r in t.get("rooms", []):
        rp = r.get("ratePlan") or {}
        if rp.get("status") not in (None, "ON_SALE"):
            continue
        tot = rp.get("totalPrice")
        if tot is None:
            continue
        if not a.allow_dorm and ROOM_DORM.search(r.get("roomName", "")):
            continue  # 침대 1개 단위 도미토리는 객실 가격 비교에서 제외
        rooms.append({"room": r.get("roomName", "?"), "total": tot,
                      "free": bool(r.get("isFreeCancellation")),
                      "label": rp.get("priceLabel") or "",
                      "cancel": next((x["title"] for x in r.get("attributes", [])
                                      if "취소" in x.get("title", "")), "")})
    if not rooms:
        return None, None
    cheapest = min(rooms, key=lambda x: x["total"])
    free = [r for r in rooms if r["free"]]
    return cheapest, (min(free, key=lambda x: x["total"]) if free else None)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--keyword", required=True, help="지역/숙소명 (예: 부산 해운대, 제주 애월)")
    p.add_argument("--in", dest="checkin", required=True, help="체크인 YYYY-MM-DD")
    p.add_argument("--out", dest="checkout", required=True, help="체크아웃 YYYY-MM-DD")
    p.add_argument("--adults", type=int, default=2)
    p.add_argument("--children", type=int, default=0)
    p.add_argument("--overseas", action="store_true", help="해외 숙소(기본은 국내)")
    p.add_argument("--min-rating", type=float, help="최소 리뷰 평점 (예: 4.0)")
    p.add_argument("--min-reviews", type=int, default=0, help="리뷰 수 하한(클라이언트 필터)")
    p.add_argument("--stars", help="fivestar|fourstar|threestar|twostar|onestar")
    p.add_argument("--types", help="HOTELS,BNB_V2,HOSTELS,MOTELS,RESORTS,PENSION_PRIVATEHOUSE,TRADITIONAL_ACCOMMODATION (쉼표)")
    p.add_argument("--services", help="WIFI,PARKING,LAUNDARY,SPA_SAUNA,FITNESS,POOL,BARBECUE,PET (쉼표)")
    p.add_argument("--min-price", type=int, help="1박(세금포함) 하한 원, 클라이언트 필터")
    p.add_argument("--max-price", type=int, help="1박(세금포함) 상한 원, 클라이언트 필터")
    p.add_argument("--max-total", type=int, help="전체 숙박 세금포함 총액 상한(클라이언트 필터)")
    p.add_argument("--free-cancel", action="store_true", help="무료취소 태그 숙소만")
    p.add_argument("--near", help="위도,경도,반경km (예: 35.658,139.7016,1.0 = 시부야역 1km). 가격순 후보의 좌표를 조회해 반경 안만 남김")
    p.add_argument("--near-max-calls", type=int, default=40, help="--near 좌표 조회 최대 횟수(429 방지)")
    p.add_argument("--allow-dorm", action="store_true", help="도미토리·캡슐·호스텔·게스트하우스도 포함(기본 제외)")
    p.add_argument("--pages", type=int, default=3, help="가져올 페이지 수(페이지당 100건, 기본 3=최대 300건)")
    p.add_argument("--top", type=int, default=10, help="출력 개수")
    p.add_argument("--detail", type=int, default=0, help="상위 N곳 객실 단위 가격 조회(최저 객실·무료취소 객실)")
    p.add_argument("--json", action="store_true", help="JSON 출력")
    a = p.parse_args()

    try:
        d_in, d_out = dt.date.fromisoformat(a.checkin), dt.date.fromisoformat(a.checkout)
    except ValueError:
        sys.exit("날짜 형식은 YYYY-MM-DD")
    nights = (d_out - d_in).days
    if nights < 1:
        sys.exit("체크아웃은 체크인보다 뒤여야 함")

    rows, total = fetch_all(a, nights)
    n_fetched = len(rows)
    rows = [r for r in rows if r["reviews"] >= a.min_reviews]
    if a.min_rating:  # 서버 minReviewRating 이 실제로는 적용되지 않아 클라이언트에서도 거른다
        rows = [r for r in rows if r["rating"] >= a.min_rating]
    if not a.allow_dorm:
        rows = [r for r in rows if not DORM.search(r["name"] + " " + r["desc"])]
    if a.free_cancel:
        rows = [r for r in rows if r["free_cancel"]]
    if a.min_price:  # 서버 minPrice/maxPrice 는 페이지 단위 후처리라 결과가 누락돼 클라이언트에서 건다
        rows = [r for r in rows if r["night_tax"] >= a.min_price]
    if a.max_price:
        rows = [r for r in rows if r["night_tax"] <= a.max_price]
    if a.max_total:
        rows = [r for r in rows if r["total"] <= a.max_total]
    rows.sort(key=lambda r: (r["total"], -r["rating"]))
    if a.near:
        lat0, lon0, rad = (float(x) for x in a.near.split(","))
        kept, calls = [], 0
        for r in rows:
            if len(kept) >= a.top or calls >= a.near_max_calls:
                break
            calls += 1
            try:
                lat, lon = locate(a, r["gid"])
            except Exception:
                continue
            if lat is None:
                continue
            r["dist_km"] = round(haversine_km(lat0, lon0, lat, lon), 2)
            if r["dist_km"] <= rad:
                kept.append(r)
        rows = kept
    else:
        rows = rows[:a.top]

    if a.detail:
        for r in rows[:a.detail]:
            try:
                r["cheapest_room"], r["cheapest_free_room"] = room_summary(a, r["gid"])
            except Exception as e:  # 개별 숙소 실패는 건너뜀
                r["detail_error"] = str(e)

    if a.json:
        print(json.dumps({"query": vars(a), "nights": nights, "server_total": total,
                          "priced_fetched": n_fetched, "results": rows}, ensure_ascii=False, indent=1))
        return

    print(f"[{a.keyword}] {a.checkin}~{a.checkout} ({nights}박) 성인{a.adults}/아동{a.children} "
          f"· 서버 전체 {total}건 중 가격 있는 {n_fetched}건만 정렬 대상 · 조회시각 {dt.datetime.now():%Y-%m-%d %H:%M}")
    if total and n_fetched < total:
        print(f"※ 인기순 상위 일부({n_fetched}건)만 정렬한 결과. 전체 최저가가 아닐 수 있어 --pages 를 늘리거나 --max-price 로 좁혀 재조회.")
    print("※ 총액=세금포함×박수. 마이리얼트립 채널 가격 스냅샷이며 최종가는 결제 직전 재확인 필요.\n")
    print("| # | 숙소 | 유형 | 평점(리뷰) | 1박(세금포함) | 총액 | 무료취소 | 링크 |")
    print("|---|---|---|---|---|---|---|---|")
    for i, r in enumerate(rows, 1):
        print(f"| {i} | {r['name']}{' (%skm)' % r['dist_km'] if 'dist_km' in r else ''} | {r['desc']} | {r['rating']}({r['reviews']}) | "
              f"{r['night_tax']:,} | {r['total']:,} | {'O' if r['free_cancel'] else '-'} | {r['url']} |")
        c, f = r.get("cheapest_room"), r.get("cheapest_free_room")
        if c:
            print(f"|  | └ 최저 객실: {c['room']} {c['total']:,}원 {c['label']} {c['cancel']}".rstrip() + " | | | | | | |")
        if f and f is not c:
            print(f"|  | └ 최저 무료취소 객실: {f['room']} {f['total']:,}원 {f['cancel']}".rstrip() + " | | | | | | |")
        if r.get("detail_error"):
            print(f"|  | └ 상세 조회 실패: {r['detail_error']} | | | | | | |")


if __name__ == "__main__":
    main()
