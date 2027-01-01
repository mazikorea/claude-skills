#!/usr/bin/env python3
"""카페24 스킨 저장 전 금지 태그 검사기 (R3.1-010). 로컬 파일만 읽고, 쇼핑몰에는 접속하지 않는다.

  check  --base 원본 --target 수정본 [--receipt 영수증.json]   (새 파일이면 --base 대신 --new)
  verify --receipt 영수증.json --target 파일 [--current 지금 서버 파일]

카페24 서버는 스킨 소스의 head 글자마다(주석·JS 문자열 안 포함) 자기 코드를 끼워 넣는다. 그래서 수정으로 새로 생긴 것만 본다.
  1) 스크립트·스타일·HTML 주석 안에서 '<' 뒤에 영문자·/·!·? 가 늘었거나 '{$'가 늘었으면 FAIL
  2) head·body·html 태그가 스크립트·주석 밖에서 늘었으면 FAIL (새 파일은 각 1쌍까지 허용)
  3) 스크립트·스타일·주석의 짝이 새로 어긋났으면 FAIL
종료 코드: 0 PASS, 1 FAIL, 2 사용법·읽기 오류
"""
import argparse, hashlib, json, re, sys
from collections import Counter
from pathlib import Path

OPEN = re.compile(r"<!--|<(script|style)\b[^>]*>", re.I)
RISKY = re.compile(r"<[A-Za-z/!?][\w:-]*|\{\$[\w.]*")
STRUCT = re.compile(r"</?(?:head|body|html)(?![\w-])", re.I)
STRAY = re.compile(r"</(?:script|style)\b|-->", re.I)


def split(text, suffix=""):
    """(스크립트·스타일·주석 안쪽 조각들 [(시작 위치, 내용)], 그 밖의 글, 안 닫힌 개수)"""
    if suffix in (".js", ".css"):
        return [(0, text)], "", 0
    inner, outer, pos, unclosed = [], [], 0, 0
    while m := OPEN.search(text, pos):
        outer.append(text[pos:m.start()])
        close = re.compile("-->" if m.group(0) == "<!--" else rf"</{m.group(1)}\s*>", re.I).search(text, m.end())
        if not close:
            inner.append((m.end(), text[m.end():]))
            return inner, "".join(outer), unclosed + 1
        inner.append((m.end(), text[m.end():close.start()]))
        pos = close.end()
    outer.append(text[pos:])
    return inner, "".join(outer), unclosed


def count(text, suffix):
    inner, outer, unclosed = split(text, suffix)
    return (Counter(t.lower() for _, body in inner for t in RISKY.findall(body)),
            Counter(t.lower() for t in STRUCT.findall(outer)),
            unclosed, len(STRAY.findall(outer)), inner)


def check(base, target, suffix=""):
    """base가 None이면 새 파일. 문제 목록을 돌려준다(빈 목록 = PASS)."""
    b_risky, b_struct, b_open, b_stray, _ = count(base or "", suffix)
    risky, struct, unclosed, stray, inner = count(target, suffix)
    found = []
    old_lines = set((base or "").splitlines())
    for token, more in sorted((risky - b_risky).items()):
        lines = sorted({target.count("\n", 0, start + m.start()) + 1 for start, body in inner for m in RISKY.finditer(body) if m.group(0).lower() == token})
        changed = [n for n in lines if target.split("\n")[n - 1].rstrip("\r") not in old_lines]
        found.append(f"스크립트·스타일·주석 안에 {token!r} {more}개 늘어남 (줄 {', '.join(map(str, (changed or lines)[:5]))})")
    for token, n in sorted(struct.items()):
        if n > (b_struct[token] if base is not None else 1):
            found.append(f"{token!r} 태그가 늘어남 ({b_struct[token]} → {n})")
    if unclosed > b_open:
        found.append("닫히지 않은 스크립트·스타일·주석이 생김")
    if stray > b_stray:
        found.append("짝 없는 닫는 태그(스크립트·스타일·주석)가 생김")
    return found


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    return Path(path).read_bytes().decode("utf-8", errors="replace")


def main(argv=None):
    ap = argparse.ArgumentParser(description="카페24 스킨 저장 전 금지 태그 검사")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    g = c.add_mutually_exclusive_group(required=True)
    g.add_argument("--base"); g.add_argument("--new", action="store_true")
    c.add_argument("--target", required=True); c.add_argument("--receipt")
    v = sub.add_parser("verify")
    v.add_argument("--receipt", required=True); v.add_argument("--target", required=True); v.add_argument("--current")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            if a.receipt:
                Path(a.receipt).unlink(missing_ok=True)   # 예전 PASS 영수증이 남아 통과로 읽히지 않게
            found = check(None if a.new else read(a.base), read(a.target), Path(a.target).suffix.lower())
            if found:
                print("FAIL 저장 금지"); print("\n".join(f"- {x}" for x in found))
                return 1
            if a.receipt:
                Path(a.receipt).write_text(json.dumps({"result": "PASS", "base_sha256": None if a.new else sha(a.base), "target_sha256": sha(a.target)}, indent=1))
            print("PASS"); return 0
        r = json.loads(Path(a.receipt).read_text())
        bad = []
        if r.get("result") != "PASS" or r.get("target_sha256") != sha(a.target):
            bad.append("검사한 파일과 내용이 다름")
        if a.current and r.get("base_sha256") != sha(a.current):
            bad.append("검사 뒤 서버 파일이 바뀜")
        print("\n".join(["FAIL 저장 금지", *(f"- {x}" for x in bad)]) if bad else "PASS")
        return 1 if bad else 0
    except (OSError, ValueError) as e:
        print(f"ERROR {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
