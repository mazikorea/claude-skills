#!/usr/bin/env python3
"""Artificial Analysis 공개 리더보드에서 모델·추론 단계별 점수를 받아 표/그래프로 만든다."""
import argparse, datetime, html, json, math, os, re, sys, urllib.request

URL = "https://artificialanalysis.ai/leaderboards/models"
VENDORS = {"Anthropic": ("Claude", "#c4643f"), "OpenAI": ("ChatGPT", "#10896b"),
           "Google": ("Gemini", "#3b6fe0"), "SpaceXAI": ("Grok", "#555b66"), "xAI": ("Grok", "#555b66")}
SKIP = ("gemma", "gpt-oss")
COST_RANGE = (0.02, 15.0)   # 작업당 USD: 100점 / 0점 (로그, 고정해서 날짜 간 비교 가능)
MIN_RANGE = (1.0, 45.0)     # 작업당 분: 100점 / 0점


def log_score(v, rng):
    if not v or v <= 0:
        return None
    lo, hi = rng
    return round(max(0.0, min(1.0, math.log(hi / v) / math.log(hi / lo))) * 100)


def parse(page):
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:\\.|[^"\\])*")\]\)', page)
    data = "".join(json.loads(c) for c in chunks)
    dec, recs = json.JSONDecoder(), {}
    for m in re.finditer(r'\{"id":"[0-9a-f-]{36}",', data):
        try:
            o, _ = dec.raw_decode(data, m.start())
        except ValueError:
            continue
        if "intelligenceIndex" in o:
            recs.setdefault(o["id"], {}).update(o)
    versions = re.findall(r"Intelligence Index v(\d+(?:\.\d+)*)", page)
    ver = max(versions, key=lambda v: [int(x) for x in v.split(".")]) if versions else "?"
    return list(recs.values()), ver


def build(recs, weights):
    live = [r for r in recs if r.get("intelligenceIndex") and not r.get("deprecated")]
    if not live:
        raise SystemExit("PARSE_FAILED: 모델 데이터를 못 찾음(사이트 구조 변경 가능). 기억으로 채우지 말 것.")
    top = max(r["intelligenceIndex"] for r in live)
    rows = []
    for r in live:
        v = VENDORS.get(r.get("modelCreatorName"))
        slug = r["release"]["slug"]
        if not v or slug.startswith(SKIP):
            continue
        cost = r.get("intelligenceIndexCostPerTask")
        sec = r.get("intelligenceIndexTimePerTask")
        mins = sec / 60 if sec else None
        effort = re.search(r"\(([^)]*)\)\s*$", r.get("shortName", ""))
        row = dict(vendor=v[0], color=v[1], model=r["release"]["name"],
                   effort=effort.group(1) if effort else "기본",
                   iq=round(r["intelligenceIndex"], 1), cost=cost, mins=mins,
                   price_in=r.get("price1mInputTokens"), price_out=r.get("price1mOutputTokens"),
                   s_cap=round(r["intelligenceIndex"] / top * 100),
                   s_cost=log_score(cost, COST_RANGE), s_speed=log_score(mins, MIN_RANGE))
        parts = (row["s_cap"], row["s_cost"], row["s_speed"])
        row["total"] = None if None in parts else round(sum(p * w for p, w in zip(parts, weights)) / sum(weights))
        rows.append(row)
    return sorted(rows, key=lambda x: (x["vendor"], x["model"], x["iq"]))


def recommend(rows, profile):
    out = []
    keys = {"cheap": lambda r: (r["cost"], r["mins"]), "fast": lambda r: (r["mins"], r["cost"]),
            "smart": lambda r: (-r["iq"], r["cost"]), "balanced": lambda r: (-r["total"], r["cost"])}
    for t in profile["tasks"]:
        pool = [r for r in rows if r["total"] is not None and r["iq"] >= t["min_iq"]
                and r["mins"] <= t.get("max_min", 1e9)]
        key = keys[t["prefer"]]
        picks = {}
        for v in ("Claude", "ChatGPT", "Gemini", "Grok"):
            c = sorted((r for r in pool if r["vendor"] == v), key=key)
            picks[v] = c[0] if c else None
        out.append((t, sorted(pool, key=key)[0] if pool else None, picks))
    return out


KEYS = {"cheap": lambda r: (r["cost"], r["mins"]), "fast": lambda r: (r["mins"], r["cost"]),
        "smart": lambda r: (-r["iq"], r["cost"]), "balanced": lambda r: (-r["total"], r["cost"])}


EFFORT_KO = {"low": "낮음", "medium": "중간", "high": "높음", "xhigh": "매우높음", "max": "최대",
             "non-reasoning": "추론없음", "기본": "기본"}


def ko(e):
    return EFFORT_KO.get(e.lower(), e)


def ranking(rows, profile):
    """항목 = 모델-추론등급 1개. 종합 점수 순으로 전부 줄 세우고, 업무별 기준선(최저 지능지수) 통과 여부를 붙인다."""
    tasks = profile["tasks"]
    L = ["", "## 업무별 기준선 (통과하려면 지능지수가 이 이상, 시간 제한이 있으면 그 안)", "",
         "| 번호 | 업무 | 기준선(지능지수) | 시간 제한 | 고르는 기준 |", "|--:|---|--:|--:|---|"]
    words = {"cheap": "최저 비용", "fast": "최단 시간", "smart": "최고 능력", "balanced": "종합 점수"}
    for n, t in enumerate(tasks, 1):
        L.append(f'| {n} | {t["name"]} | {t["min_iq"]} | {num(t.get("max_min"), "{}분")} | {words[t["prefer"]]} |')
    items = sorted((r for r in rows if r["total"] is not None), key=lambda r: (-r["total"], r["cost"]))
    L += ["", "## 전체 순위 (모델-추론등급 1항목 = 1줄, 종합 점수 순)", "",
          "통과 업무 = 위 번호 중 그 항목이 기준선(지능지수·시간)을 넘는 업무.", "",
          "| 순위 | 모델 · 추론등급 | 종합 | 지능지수 | 능력 | 비용 | 속도 | 통과 업무 |", "|--:|---|--:|--:|--:|--:|--:|---|"]
    for k, r in enumerate(items, 1):
        ok = [str(n) for n, t in enumerate(tasks, 1) if r["iq"] >= t["min_iq"] and r["mins"] <= t.get("max_min", 1e9)]
        L.append(f'| {k} | {r["model"]} {ko(r["effort"])} | **{r["total"]}** | {r["iq"]} | {r["s_cap"]} | {r["s_cost"]} | {r["s_speed"]} | {",".join(ok) or "-"} |')
    L += ["", "## 업무별 순위 (기준선 통과 항목만, 고르는 기준 순, 상위 8)"]
    for n, t in enumerate(tasks, 1):
        pool = sorted((r for r in items if r["iq"] >= t["min_iq"] and r["mins"] <= t.get("max_min", 1e9)), key=KEYS[t["prefer"]])
        L += ["", f'### {n}. {t["name"]} (기준선 {t["min_iq"]}, {words[t["prefer"]]} 순)', "",
              "| 순위 | 모델 · 추론등급 | 지능지수 | 종합 | 작업당 달러 | 작업당 분 |", "|--:|---|--:|--:|--:|--:|"]
        for k, r in enumerate(pool[:8], 1):
            L.append(f'| {k} | {r["model"]} {ko(r["effort"])} | {r["iq"]} | {r["total"]} | {r["cost"]:.2f} | {r["mins"]:.1f} |')
    return "\n".join(L) + "\n"


def label(r):
    return "-" if not r else f'{r["model"]} {ko(r["effort"])}'


def num(v, fmt="{}"):
    return "-" if v is None else fmt.format(v)


def tables(rows, recs_, meta):
    L = [f"# LLM 추론 단계별 점수 ({meta})", "",
         "점수는 100점 만점. 능력=전체 모델 최고점 대비, 비용·속도=고정 눈금 로그 환산. '-'는 원천에 값 없음.", ""]
    head = "| 계열 | 모델 | 추론 | 능력 | 비용 | 속도 | 종합 | 지능지수 | $/작업 | 분/작업 | 입력/출력 $/1M |"
    L += [head, "|---|---|---|--:|--:|--:|--:|--:|--:|--:|--:|"]
    for r in rows:
        L.append(f'| {r["vendor"]} | {r["model"]} | {ko(r["effort"])} | {r["s_cap"]} | {num(r["s_cost"])} | {num(r["s_speed"])} | '
                 f'**{num(r["total"])}** | {r["iq"]} | {num(r["cost"], "{:.2f}")} | {num(r["mins"], "{:.1f}")} | '
                 f'{num(r["price_in"])}/{num(r["price_out"])} |')
    if recs_:
        L += ["", "## 업무별 추천", "", "| 업무 | 조건 | 전체 1순위 | Claude | ChatGPT | Gemini | Grok |", "|---|---|---|---|---|---|---|"]
        words = {"cheap": "최저 비용", "fast": "최단 시간", "smart": "최고 능력", "balanced": "종합 점수"}
        for t, best, p in recs_:
            cond = f'지수 {t["min_iq"]}+' + (f', {t["max_min"]}분 이내' if "max_min" in t else "") + f', {words[t["prefer"]]}'
            L.append(f'| {t["name"]} | {cond} | **{label(best)}** | ' + " | ".join(label(p[v]) for v in ("Claude", "ChatGPT", "Gemini", "Grok")) + " |")
    return "\n".join(L) + "\n"


def scatter(rows, xkey, title, xlabel):
    pts = [r for r in rows if r[xkey]]
    W, H, L, R, T, B = 1080, 560, 60, 170, 20, 50
    lx = [math.log10(r[xkey]) for r in pts]
    x0, x1 = min(lx), max(lx)
    y1 = math.ceil(max(r["iq"] for r in pts) / 10) * 10
    X = lambda v: L + (math.log10(v) - x0) / ((x1 - x0) or 1) * (W - L - R)
    Y = lambda v: H - B - v / y1 * (H - T - B)
    s = [f'<h2>{title}</h2><svg viewBox="0 0 {W} {H}" width="100%" font-size="11">']
    for g in range(0, y1 + 1, 10):
        s.append(f'<line x1="{L}" x2="{W-R}" y1="{Y(g)}" y2="{Y(g)}" stroke="#e5e5e5"/><text x="{L-8}" y="{Y(g)+4}" text-anchor="end">{g}</text>')
    for g in (0.01, 0.03, 0.1, 0.3, 1, 3, 10, 30):
        if x0 <= math.log10(g) <= x1:
            s.append(f'<text x="{X(g)}" y="{H-B+18}" text-anchor="middle">{g}</text>')
    s.append(f'<text x="{(W-R)/2}" y="{H-8}">{xlabel} (로그 눈금, 왼쪽이 유리)</text><text x="8" y="14">지능지수</text>')
    models = {}
    for r in pts:
        models.setdefault(r["model"], []).append(r)
    ends = []
    for name, rs in models.items():
        rs.sort(key=lambda r: r["iq"])
        c = rs[0]["color"]
        if len(rs) > 1:
            s.append(f'<polyline fill="none" stroke="{c}" stroke-width="1.5" opacity=".55" points="' + " ".join(f'{X(r[xkey]):.1f},{Y(r["iq"]):.1f}' for r in rs) + '"/>')
        for r in rs:
            s.append(f'<circle cx="{X(r[xkey]):.1f}" cy="{Y(r["iq"]):.1f}" r="4" fill="{c}"><title>{html.escape(label(r))} · 지수 {r["iq"]} · {r[xkey]:.2f}</title></circle>')
        e = rs[-1]
        ends.append([Y(e["iq"]), X(e[xkey]), name, c])
    last = -99
    for y, x, name, c in sorted(ends):
        ty = max(y, last + 13)
        last = ty
        s.append(f'<line x1="{x}" y1="{y}" x2="{W-R+6}" y2="{ty}" stroke="{c}" opacity=".25"/><text x="{W-R+10}" y="{ty+4}" fill="{c}">{html.escape(name)}</text>')
    return "".join(s) + "</svg>"


def bars(rows):
    top = sorted((r for r in rows if r["total"] is not None), key=lambda r: -r["total"])[:20]
    s = ['<h2>종합 점수 상위 20</h2><svg viewBox="0 0 1080 %d" width="100%%" font-size="12">' % (len(top) * 24 + 10)]
    for i, r in enumerate(top):
        y = i * 24 + 6
        s.append(f'<text x="0" y="{y+13}">{html.escape(label(r))}</text><rect x="300" y="{y}" width="{r["total"]*7}" height="17" fill="{r["color"]}"/>'
                 f'<text x="{306+r["total"]*7}" y="{y+13}">{r["total"]} (능력 {r["s_cap"]} · 비용 {r["s_cost"]} · 속도 {r["s_speed"]})</text>')
    return "".join(s) + "</svg>"


def md_to_html(md):
    out, in_t = [], False
    for line in md.splitlines():
        if line.startswith("|"):
            if set(line) <= set("|-: "):
                continue
            tag = "td" if in_t else "th"
            if not in_t:
                out.append("<table>")
                in_t = True
            cells = [html.escape(c.strip()).replace("**", "") for c in line.strip("|").split("|")]
            out.append("<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in cells) + "</tr>")
            continue
        if in_t:
            out.append("</table>")
            in_t = False
        if line.startswith("## "):
            out.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line:
            out.append(f"<p>{html.escape(line)}</p>")
    if in_t:
        out.append("</table>")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.expanduser("~/Downloads/llm-scores"))
    ap.add_argument("--profile", default=os.path.expanduser("~/.claude/references/llm-model-work-profile.json"))
    ap.add_argument("--weights", default="50,25,25", help="능력,비용,속도")
    ap.add_argument("--models", default="", help="쉼표 구분 필터(예: sonnet,opus,gemini)")
    ap.add_argument("--html", help="저장해 둔 원천 페이지로 실행(시험용)")
    a = ap.parse_args()
    if a.html:
        page = open(a.html, encoding="utf-8").read()
    else:
        req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")
    recs, ver = parse(page)
    weights = [float(x) for x in a.weights.split(",")]
    allrows = build(recs, weights)
    rows = allrows
    if a.models:
        want = [w.strip().lower() for w in a.models.split(",") if w.strip()]
        rows = [r for r in allrows if any(w in f'{r["vendor"]} {r["model"]}'.lower() for w in want)]
        if not rows:
            raise SystemExit("NO_MATCH: 필터에 맞는 모델 없음 — " + ", ".join(sorted({r['model'] for r in allrows})))
    missing = [v for v in ("Claude", "ChatGPT", "Gemini", "Grok") if not any(r["vendor"] == v for r in allrows)]
    today = datetime.date.today().isoformat()
    meta = f"Artificial Analysis Intelligence Index v{ver}, {today} 조회, 가중치 능력/비용/속도 {a.weights}"
    if missing:
        meta += f", 원천에 없음: {'·'.join(missing)}"
    profile = json.load(open(a.profile, encoding="utf-8")) if os.path.exists(a.profile) else None
    md = tables(rows, recommend(allrows, profile) if profile else None, meta)
    if profile:
        md += ranking(allrows, profile)
    os.makedirs(a.out, exist_ok=True)
    base = os.path.join(a.out, f"llm-scores-{today}" + ("-filtered" if a.models else ""))
    open(base + ".md", "w", encoding="utf-8").write(md)
    json.dump({"meta": meta, "rows": rows}, open(base + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    css = ("body{font-family:-apple-system,sans-serif;margin:24px;max-width:1120px;background:#fff;color:#222}"
           "table{border-collapse:collapse;font-size:12px}td,th{border-bottom:1px solid #eee;padding:4px 8px;text-align:left}th{background:#f4f4f4}")
    graphs = scatter(rows, "cost", "능력 대비 비용 (같은 선 = 같은 모델의 추론 단계)", "작업당 USD") + \
        scatter(rows, "mins", "능력 대비 소요시간", "작업당 분") + bars(rows)
    open(base + ".html", "w", encoding="utf-8").write(
        f'<!doctype html><meta charset="utf-8"><style>{css}</style><p>{html.escape(meta)}</p>{graphs}{md_to_html(md)}')
    print(md)
    print("FILES:", base + ".html", base + ".md", base + ".json")


if __name__ == "__main__":
    sys.exit(main())
