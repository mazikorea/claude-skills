"""adapt: 레퍼런스 묶음을 부위별로 읽어 두고(lookmodel), 사진마다 그 사진 상태를 재서 최적으로 맞추는 적응형 톤 보정.
부위 = 피부(사람 영역) / 중성 배경·옷(그림자·중간·밝은 곳 틴트) / 어두운 끝·밝은 끝 / 진한 색(채도 한계).
픽셀 생성 없음(밝기곡선·색 이동만). 사진 상태(노출·색 캐스트)를 재서 목표까지의 차이만 옮기고, 검정 뭉개짐·뿌옇게 뜸·색 터짐은 제한한다.
사용: python3 adapt.py build <링크>   → ../filters/<링크>.look.json  (레퍼런스 부위별 목표)
      코드에서: adapt.apply(rgb, look, strength, pmask)"""
import sys, os, json, glob, tempfile, numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
from PIL import Image
from tone import rgb2lab, lab2rgb

def skin_w(L, C, h):
    """피부색 후보 가중(0~1): 색상 10~85°, 채도 6~50, 밝기 22~90."""
    return (np.clip((h - 10) / 8, 0, 1) * np.clip((85 - h) / 8, 0, 1) * np.clip((C - 6) / 4, 0, 1) * np.clip((55 - C) / 8, 0, 1)
            * np.clip((L - 22) / 6, 0, 1) * np.clip((90 - L) / 6, 0, 1)).astype(np.float32)

def lch(lab):
    a, b = lab[..., 1], lab[..., 2]; return lab[..., 0], np.hypot(a, b), np.degrees(np.arctan2(b, a)) % 360

def measure(lab, pm=None, n=60000, seed=0):
    """사진(또는 묶음) 부위별 측정. lab (…,3), pm 사람마스크(0~1 또는 None)."""
    f = lab.reshape(-1, 3); w = None if pm is None else pm.reshape(-1)
    if len(f) > n:
        ix = np.random.default_rng(seed).choice(len(f), n, replace=False); f = f[ix]; w = None if w is None else w[ix]
    L, C, h = lch(f); sk = skin_w(L, C, h)
    if w is not None and (w > .5).sum() > 300: sk = sk * (w > .5)               # 사람이 있으면 사람 안의 피부색만
    m = dict(p1=float(np.percentile(L, 1)), p5=float(np.percentile(L, 5)), p50=float(np.percentile(L, 50)), p95=float(np.percentile(L, 95)), p99=float(np.percentile(L, 99)))
    ok = sk > .5; m['skin_n'] = int(ok.sum())
    if ok.sum() > 300: m.update(skin_L=float(np.median(L[ok])), skin_C=float(np.median(C[ok])), skin_h=float(np.median(h[ok])))
    col = C > 8; m['col_C50'] = float(np.median(C[col])) if col.sum() > 100 else None
    m['col_C75'] = float(np.percentile(C[col], 75)) if col.sum() > 100 else None; m['col_C90'] = float(np.percentile(C[col], 90)) if col.sum() > 100 else None
    m['vivid_C97'] = float(np.percentile(C[col], 97)) if col.sum() > 100 else None
    neu = (C < 10) & ~ok
    for nm, lo, hi in (('sh', 0, 35), ('md', 35, 65), ('hi', 65, 101)):
        z = neu & (L >= lo) & (L < hi)
        m[f'tint_{nm}'] = [float(f[z, 1].mean()), float(f[z, 2].mean())] if z.sum() > 300 else None
    return m

def build(link):
    import fit4, refgate
    pooled = []; pms = []
    for fpath in sorted(glob.glob(fit4.REF + fit4.PREFIX[link] + '*')):
        im = fit4.fit.trim_border(Image.open(fpath).convert('RGB')); im.thumbnail((300, 300), Image.LANCZOS)
        x = np.asarray(im, np.float32) / 255; lab = rgb2lab(x)
        if (lab[..., 0] > 96).mean() > .55 and np.hypot(lab[..., 1], lab[..., 2]).mean() < 3: continue   # 로고·흰 이미지 제외
        t = tempfile.mktemp(suffix='.jpg'); im.save(t); pm = refgate.person_mask(t, im.size); os.remove(t)
        pooled.append(lab); pms.append(pm.astype(np.float32) if pm is not None else np.zeros(lab.shape[:2], np.float32))
    allf = np.concatenate([l.reshape(-1, 3) for l in pooled]); allm = np.concatenate([m.reshape(-1) for m in pms])
    m = measure(allf, allm, n=400000); m['link'] = link; m['n_images'] = len(pooled)
    # 사람이 없는 레퍼런스(제품·풍경)는 사람 마스크가 비어 피부색 후보 전체로 대체됨 → skin_n 로 확인
    json.dump(m, open(os.path.join(H, '..', 'filters', f'{link}.look.json'), 'w'), ensure_ascii=False, indent=1); return m

def _curve(ph, look, s):
    """밝기 곡선: 사진의 검정·그림자·중간·밝은 곳·흰색 지점을 레퍼런스 쪽으로 옮기되 이동량에 상한(검정 들뜸·뭉개짐 방지). 기울기가 과하면 강도를 줄여 재시도."""
    for _ in range(6):
        t1 = ph['p1'] + np.clip(look['p1'] - ph['p1'], -1.5, 3) * s
        t5 = ph['p5'] + np.clip(look['p5'] - ph['p5'], -2, 5) * s
        t50 = ph['p50'] + np.clip(look['p50'] - ph['p50'], -10, 10) * s
        t95 = ph['p95'] + np.clip(look['p95'] - ph['p95'], -8, 6) * s
        t99 = min(98.5, ph['p99'] + np.clip(look['p99'] - ph['p99'], -6, 4) * s)
        xs = [0, ph['p1'], ph['p5'], ph['p50'], ph['p95'], ph['p99'], 100]; ys = [0, t1, t5, t50, t95, t99, 100]
        kx, ky = [xs[0]], [ys[0]]
        for x, y in zip(xs[1:], ys[1:]):                                   # 지점이 겹치면 건너뛰고, 값은 단조 증가 유지
            if x > kx[-1] + 1.0 and y > ky[-1] + 0.5: kx.append(x); ky.append(y)
        if kx[-1] < 100: kx.append(100); ky.append(max(100, ky[-1] + .5))
        g = np.linspace(0, 100, 1001); lut = np.interp(g, kx, ky)
        k = np.exp(-0.5 * (np.arange(-40, 41) / 14.0) ** 2); k /= k.sum()   # 모서리 완만하게
        lut = np.convolve(np.pad(lut, 40, mode='edge'), k, mode='valid')[:1001]; lut[0] = 0; lut = np.maximum.accumulate(lut)
        sl = np.diff(lut)[50:950] / (g[1] - g[0])
        if sl.max() <= 1.7 and sl.min() >= 0.55: break
        s *= 0.8
    return g, lut

def _soft(a, sg):
    """실수 마스크를 부드럽게(축소→확대). PIL 가우시안은 실수 모드 미지원이라 이 방식 사용."""
    H_, W_ = a.shape; f = max(2, int(sg * 2)); im = Image.fromarray(a.astype(np.float32), mode='F')
    sm = im.resize((max(8, W_ // f), max(8, H_ // f)), Image.BILINEAR).resize((W_, H_), Image.BICUBIC)
    return np.clip(np.asarray(sm, np.float32), 0, 1)

def _wrap(d): return (d + 180) % 360 - 180

def apply(rgb, look, strength=1.0, pmask=None):
    """적응형 톤 보정. 사진 상태를 부위별로 재고(측정), 레퍼런스 목표(look)와의 차이만 제한 안에서 옮긴다.
    순서: 밝기곡선 → 중성색 틴트(그림자·중간·밝은 곳) → 피부(사람 영역만) → 전체 채도·진한 색 한계. 픽셀 생성 없음."""
    s = float(strength); lab = rgb2lab(rgb).astype(np.float32); Hh, Ww = lab.shape[:2]
    pm = None if pmask is None else np.clip(pmask, 0, 1).astype(np.float32)
    has_person = pm is not None and float((pm > .5).mean()) > 0.004
    ph = measure(lab, pm)
    # 1) 밝기 곡선
    g, lut = _curve(ph, look, s); lab[..., 0] = np.interp(lab[..., 0], g, lut).astype(np.float32)
    L = lab[..., 0]; C = np.hypot(lab[..., 1], lab[..., 2]); h = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360
    skw = skin_w(L, C, h) * np.clip((40 - C) / 6, 0, 1) * (pm if has_person else 0)   # 피부 마스크: 사람 안의 피부색 후보만(진한 빨강·주황 소품 제외)
    if has_person:
        sg = max(2.0, Ww / 450); skw = _soft(skw, sg)   # 픽셀 단위 흔들림 제거
    # 2) 중성색 틴트(그림자·중간·밝은 곳별)
    ph2 = measure(lab, pm); d = {}
    for nm in ('sh', 'md', 'hi'):
        a, b = look.get(f'tint_{nm}'), ph2.get(f'tint_{nm}')
        d[nm] = (np.clip(np.array(a) - np.array(b), -3.5, 3.5) * s) if (a and b) else np.zeros(2)
    wsh = np.clip((48 - L) / 26, 0, 1); whi = np.clip((L - 52) / 24, 0, 1); wmd = np.clip(1 - wsh - whi, 0, 1)
    wt = (0.4 + 0.6 * np.clip((16 - C) / 8, 0, 1)) * (1 - 0.8 * skw)
    for ch in (0, 1): lab[..., 1 + ch] += wt * (wsh * d['sh'][ch] + wmd * d['md'][ch] + whi * d['hi'][ch])
    # 3) 피부(사람 영역만): 밝기·채도·색상을 레퍼런스 피부 쪽으로
    if has_person and look.get('skin_n', 0) > 300 and ph2.get('skin_n', 0) > 300:
        ph3 = measure(lab, pm)
        if 'skin_L' in ph3 and 'skin_L' in look:
            lab[..., 0] += skw * np.clip(look['skin_L'] - ph3['skin_L'], -8, 8) * s
            rc = np.clip(look['skin_C'] / max(ph3['skin_C'], 1), 0.85, 1.35); dh = np.clip(_wrap(look['skin_h'] - ph3['skin_h']), -10, 10) * s
            C = np.hypot(lab[..., 1], lab[..., 2]); h = np.degrees(np.arctan2(lab[..., 2], lab[..., 1]))
            C = C * (1 + (rc - 1) * s * skw); h = np.radians(h + dh * skw); lab[..., 1] = C * np.cos(h); lab[..., 2] = C * np.sin(h)
    # 4) 전체 채도(피부 제외)와 진한 색 한계
    C = np.hypot(lab[..., 1], lab[..., 2]); ph4 = measure(lab, pm)
    if look.get('col_C75') and ph4.get('col_C75'):
        r = np.clip(look['col_C75'] / ph4['col_C75'], 0.6, 1.08); k = 1 + (r - 1) * s * (1 - skw) * np.clip((C - 6) / 6, 0, 1)
        lab[..., 1] *= k; lab[..., 2] *= k; C = C * k
    if look.get('vivid_C97') and ph4.get('vivid_C97') and ph4['vivid_C97'] > look['vivid_C97'] * 1.05:
        cap = look['vivid_C97'] * 1.05; over = np.clip(C - cap, 0, None); k = 1 - 0.5 * s * over / np.maximum(C, 1e-3)
        lab[..., 1] *= k; lab[..., 2] *= k
    return lab2rgb(lab)

if __name__ == '__main__':
    if sys.argv[1] == 'build':
        for l in (sys.argv[2:] or ['nancy', 'cottle', 'r19']):
            m = build(l); print(l, {k: (round(v, 1) if isinstance(v, float) else v) for k, v in m.items()})
