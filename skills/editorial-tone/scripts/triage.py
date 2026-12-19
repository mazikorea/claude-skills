#!/usr/bin/env python3
"""촬영본 보정 가능 여부 빠른 분류 (editorial-tone).

보정으로 복구 못 하는 것만 본다:
  1) 날아간 밝은 부분(하이라이트 손실)  2) 뭉개진 어두운 부분(암부 손실)  3) 초점·흔들림.
1단계: 카메라 JPG(또는 RAW 내장 미리보기)를 1/4~1/8 크기로 빠르게 읽어 후보를 고른다.
2단계: 후보 중 RAW(DNG·CR2 등)가 있으면 센서 원본 값으로 하이라이트 손실을 확정한다
       (RAW는 JPG보다 밝은 쪽 여유가 있어 JPG에서 하얗게 보여도 복구되는 경우가 많다).

사용: triage.py <폴더> [--out 결과폴더] [--workers 8]
결과: <out>/triage.csv, <out>/index.html (문제 후보 썸네일 시트)
"""
import argparse, csv, html, io, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from PIL import Image

RAW_EXT = {'.dng', '.cr2', '.cr3', '.nef', '.arw', '.raf', '.orf', '.rw2'}
JPG_EXT = {'.jpg', '.jpeg'}

# 기준값 (설계값)
HL_JPG = 0.02     # JPG에서 채널 하나라도 250 이상인 화소 비율 > 2% → 후보
HL_RAW = 0.005    # RAW 센서값이 포화(백색점 97%↑)인 화소 비율 > 0.5% → 하이라이트 손실 확정
SH_JPG = 0.15     # 밝기 6 이하 화소 비율 > 15% → 암부 손실 후보
SHARP_MIN = 60.0       # 큰 미리보기(1/4 크기 JPG): 가장 선명한 구역(상위 5% 타일) 라플라시안 분산 < 60 → 흔들림 후보
SHARP_MIN_SMALL = 240.0  # 640px 내장 미리보기 기준(2026-12-19 라이카 3,042컷 육안 보정: 240 이하만 실제 흔들림)
# 주의: 미리보기로는 '얼굴 초점이 살짝 빗나감'은 못 잡는다. 무늬 없는 벽·작은 인물도 점수가 낮게 나온다.


def lap_sharp(gray, t=64):
    g = gray.astype(np.float32)
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    h, w = lap.shape
    vals = [lap[y:y + t, x:x + t].var() for y in range(0, h - t, t) for x in range(0, w - t, t)]
    return float(np.percentile(vals, 95)) if vals else 0.0


def head_preview(path, nbytes=262144, minw=500):
    """파일 앞부분만 읽어 내장 JPEG 미리보기(가로 500px 이상 중 가장 작은 것)를 꺼낸다. 느린 카드 리더용."""
    with open(path, 'rb') as fh:
        head = fh.read(nbytes)
    best = None
    i = 0
    while True:
        j = head.find(b'\xff\xd8\xff', i)
        if j < 0:
            break
        i = j + 3
        try:
            im = Image.open(io.BytesIO(head[j:]))
            if im.size[0] >= minw and (best is None or im.size[0] < best.size[0]):
                im.load()
                best = im
        except Exception:
            pass
    return best.convert('RGB') if best else None


def load_preview(path, fast=False):
    ext = os.path.splitext(path)[1].lower()
    if fast:
        im = head_preview(path)
        if im is not None:
            return im
    if ext in JPG_EXT:
        im = Image.open(path)
        im.draft('RGB', (1600, 1600))
        return im.convert('RGB')
    import rawpy
    with rawpy.imread(path) as r:
        th = r.extract_thumb()
        if th.format == rawpy.ThumbFormat.JPEG:
            return Image.open(io.BytesIO(th.data)).convert('RGB')
        return Image.fromarray(th.data).convert('RGB')


def raw_clip(path):
    import rawpy
    with rawpy.imread(path) as r:
        a = r.raw_image_visible[::4, ::4]
        wl = float(r.white_level)
        return float((a >= 0.97 * wl).mean())


FAST = False
NO_RAW = False


def _init(fast, no_raw):
    global FAST, NO_RAW
    FAST, NO_RAW = fast, no_raw


def analyze(item):
    stem, files = item
    prev = (files.get('raw') or files.get('jpg')) if FAST else (files.get('jpg') or files.get('raw'))
    row = {'name': stem, 'jpg': files.get('jpg', ''), 'raw': files.get('raw', '')}
    try:
        im = load_preview(prev, FAST)
        a = np.asarray(im)
        luma = (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2])
        row['hl_jpg'] = float((a.max(axis=2) >= 250).mean())
        row['sh_jpg'] = float((luma <= 6).mean())
        row['sharp'] = lap_sharp(luma, 32 if luma.shape[1] < 1000 else 64)
        row['hl_raw'] = ''
        if row['hl_jpg'] > HL_JPG and files.get('raw') and not NO_RAW:
            row['hl_raw'] = raw_clip(files['raw'])
        flags = []
        if row['hl_jpg'] > HL_JPG:
            if row['hl_raw'] == '' and files.get('raw'):
                flags.append('하이라이트손실 후보(RAW 미확인)')
            elif row['hl_raw'] == '':
                flags.append('하이라이트손실(JPG만 있음)')
            elif row['hl_raw'] > HL_RAW:
                flags.append('하이라이트손실(RAW 확정)')
        if row['sh_jpg'] > SH_JPG:
            flags.append('암부뭉개짐 후보')
        if row['sharp'] < (SHARP_MIN_SMALL if luma.shape[1] < 1000 else SHARP_MIN):
            flags.append('초점·흔들림 후보')
        row['flags'] = ' / '.join(flags)
        # 썸네일 (결과 시트용)
        t = im.copy(); t.thumbnail((360, 360))
        buf = io.BytesIO(); t.save(buf, 'JPEG', quality=70)
        row['_thumb'] = buf.getvalue()
    except Exception as e:  # noqa
        row['flags'] = f'읽기실패: {e}'
        row['_thumb'] = b''
    return row


def collect(root):
    groups = {}
    for d, _, fs in os.walk(root):
        for f in fs:
            if f.startswith('.'):
                continue
            ext = os.path.splitext(f)[1].lower()
            kind = 'raw' if ext in RAW_EXT else 'jpg' if ext in JPG_EXT else None
            if not kind:
                continue
            key = os.path.join(os.path.relpath(d, root), os.path.splitext(f)[0])
            groups.setdefault(key, {})[kind] = os.path.join(d, f)
    return sorted(groups.items())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root')
    ap.add_argument('--out', default='triage_out')
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--fast', action='store_true', help='내장 미리보기만 읽기(느린 카드 리더)')
    ap.add_argument('--no-raw', action='store_true', help='RAW 하이라이트 확정 단계 생략')
    o = ap.parse_args()
    global FAST, NO_RAW
    FAST, NO_RAW = o.fast, o.no_raw
    items = collect(o.root)
    os.makedirs(os.path.join(o.out, 'thumbs'), exist_ok=True)
    rows = []
    with ProcessPoolExecutor(o.workers, initializer=_init, initargs=(o.fast, o.no_raw)) as ex:
        for i, r in enumerate(ex.map(analyze, items, chunksize=4), 1):
            if r['flags'] and r['_thumb']:
                tp = os.path.join('thumbs', r['name'].replace(os.sep, '_') + '.jpg')
                with open(os.path.join(o.out, tp), 'wb') as f:
                    f.write(r['_thumb'])
                r['thumb'] = tp
            r.pop('_thumb', None)
            rows.append(r)
            if i % 200 == 0:
                print(f'{i}/{len(items)}', file=sys.stderr, flush=True)
    keys = ['name', 'flags', 'hl_jpg', 'hl_raw', 'sh_jpg', 'sharp', 'jpg', 'raw']
    with open(os.path.join(o.out, 'triage.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, keys, extrasaction='ignore'); w.writeheader(); w.writerows(rows)
    bad = [r for r in rows if r['flags']]
    order = ['하이라이트손실(RAW 확정)', '하이라이트손실 후보(RAW 미확인)', '하이라이트손실(JPG만 있음)', '암부뭉개짐 후보', '초점·흔들림 후보', '읽기실패']
    cnt = {k: sum(1 for r in bad if k in r['flags']) for k in order}
    parts = [f'<html><meta charset="utf-8"><title>보정 불가 후보</title><style>body{{font-family:-apple-system;margin:20px;background:#111;color:#eee}}'
             f'.g{{display:flex;flex-wrap:wrap;gap:8px}}.c{{width:240px;font-size:11px}}.c img{{width:240px}}h2{{margin-top:28px}}</style>'
             f'<h1>보정 불가 후보 {len(bad)} / 전체 {len(rows)}컷</h1><p>' +
             ' · '.join(f'{k} {v}' for k, v in cnt.items() if v) + '</p>']
    for k in order:
        sel = [r for r in bad if k in r['flags']]
        if not sel:
            continue
        parts.append(f'<h2>{html.escape(k)} ({len(sel)})</h2><div class="g">')
        for r in sel:
            img = f'<img src="{html.escape(r.get("thumb", ""))}" loading="lazy">' if r.get('thumb') else ''
            parts.append(f'<div class="c">{img}<br>{html.escape(r["name"])}<br>{html.escape(r["flags"])}</div>')
        parts.append('</div>')
    with open(os.path.join(o.out, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(''.join(parts))
    print(f'전체 {len(rows)} / 후보 {len(bad)}', cnt)


if __name__ == '__main__':
    main()
