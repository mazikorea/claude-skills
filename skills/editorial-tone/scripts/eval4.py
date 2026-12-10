"""film4 필터 검수: 학습에 안 쓴 RAW 묶음에 적용해 ① 링크별 재현 ② 링크끼리 구분 ③ 인물 피부 안전 ④ 하이라이트 손실을 판정.
사용: python3 eval4.py <RAW폴더|FiveK시험> [필터json 폴더(work4)]"""
import sys, os, glob, json, tempfile, numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
from PIL import Image
from tone import rgb2lab, lab2rgb
import film2, film4, fit4, refgate

LINKS = ['nancy', 'cottle', 'r19']
TOL = dict(qL=4.0, qC=4.0, tint=1.5)          # 허용 오차(Lab 단위) — 묶음 특징 하나하나가 이 안이면 "같은 톤" 근거


def load_set(src):
    fs = sorted(f for f in glob.glob(src + '/*') if f.lower().endswith(('.dng', '.cr3', '.nef', '.arw', '.cr2', '.raf', '.jpg', '.jpeg', '.png')))
    out = []
    for p in fs:
        try:
            x = fit4.load_raw_small(p, 260) if not p.lower().endswith(('.jpg', '.jpeg', '.png')) else None
            if x is None:
                im = Image.open(p).convert('RGB'); im.thumbnail((260, 260)); x = np.asarray(im, np.float32) / 255
            out.append((os.path.basename(p), film2.normalize(x)))
        except Exception as e: print('로드 실패', p, e)
    return out


def skin_stats(rgb, pm):
    lab = rgb2lab(rgb).reshape(-1, 3); L, a, b = lab.T; C = np.hypot(a, b); h = np.degrees(np.arctan2(b, a)) % 360
    m = pm.reshape(-1) & (C > 6) & (C < 50) & (h > 10) & (h < 85) & (L > 30) & (L < 88)
    return (float(np.median(h[m])), float(C[m].mean()), int(m.sum())) if m.sum() > 150 else None


def evaluate(params_by_link, imgs, verbose=True):
    names = [n for n, _ in imgs]; xs = [x for _, x in imgs]
    refs = {l: fit4.features(fit4.pool_of(fit4.ref_images(l))) for l in LINKS}
    res = {}
    # 인물 마스크(입력 기준 1회)
    pms = []
    for n, x in imgs:
        t = tempfile.mktemp(suffix='.jpg'); Image.fromarray((x * 255 + .5).astype(np.uint8)).save(t)
        pms.append(refgate.person_mask(t, (x.shape[1], x.shape[0]))); os.remove(t)
    base_feat = fit4.features(fit4.pool_of(xs))
    res['원본'] = {l: round(fit4.dist(base_feat, refs[l]), 1) for l in LINKS}
    for fl, p in params_by_link.items():
        outs = [film4.apply(x, p) for x in xs]
        feat = fit4.features(fit4.pool_of(outs))
        row = {l: round(fit4.dist(feat, refs[l]), 1) for l in LINKS}
        # 특징별 편차(자기 링크 기준)
        dev = {}
        r = refs[fl]
        for k in ('qL', 'qC', 'tint'):
            d = np.abs(feat[k] - r[k]); d = d[~np.isnan(d)]; dev[k] = (float(d.max()), float(np.mean(d <= TOL[k])))
        # 피부 안전·하이라이트
        sk_ok, sk_n, clip_ok = 0, 0, 0
        for (n, x), y, pm in zip(imgs, outs, pms):
            if pm is not None:
                a, b = skin_stats(x, pm), skin_stats(y, pm)
                if a and b:
                    sk_n += 1; sk_ok += (abs(b[0] - a[0]) <= 10 and b[1] - a[1] <= 8 and 25 <= b[0] <= 80)
            cl = lambda z: float((z.max(-1) > .995).mean())
            clip_ok += (cl(y) - cl(x) <= .03)
        res[fl] = dict(거리=row, 특징편차=dev, 피부안전=f'{sk_ok}/{sk_n}', 하이라이트안전=f'{clip_ok}/{len(imgs)}',
                       구분=min(row, key=row.get) == fl)
    return res


if __name__ == '__main__':
    src = sys.argv[1]
    if src == 'fivek': src = os.path.expanduser('~/Downloads/fivek/dng')
    wd = sys.argv[2] if len(sys.argv) > 2 else fit4.CACHE
    P = {l: json.load(open(f'{wd}/{l}.json'))['params'] for l in LINKS if os.path.exists(f'{wd}/{l}.json')}
    imgs = load_set(src); print('사진', len(imgs))
    r = evaluate(P, imgs); print(json.dumps(r, ensure_ascii=False, indent=1))
