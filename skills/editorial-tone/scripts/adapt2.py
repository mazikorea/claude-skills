"""adapt2: 레퍼런스 묶음을 '상황별'로 읽어 두고(상황 묶음), 입력 사진의 상황을 판별해 그 상황의 룩으로 맞추는 적응형 톤 보정.
adapt(v1)과의 차이:
 1) 레퍼런스를 한 개 평균으로 뭉개지 않고 장별로 재서 상황(밝기 키·대비·색온도·하늘·사람·질감)으로 묶는다.
 2) 입력 사진이 어느 상황인지 판별해 가까운 묶음의 룩을 가중 혼합해 쓰고, 어느 묶음과도 멀면(레퍼런스에 없는 상황) 강도를 낮춘다.
 3) 색 보호: 중성색 틴트는 무채색 픽셀에만, 색 있는 옷·소품은 채도만 조절하고 색상각은 건드리지 않는다(붉은 옷 주황 쏠림 방지).
픽셀 생성 없음(밝기곡선·색 이동만).
사용: python3 adapt2.py build <링크...>  → ../filters/<링크>.look2.json
      코드에서: adapt2.apply(rgb, look2, strength, pmask)"""
import sys, os, json, glob, tempfile, numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
from PIL import Image
from tone import rgb2lab, lab2rgb
import adapt
from adapt import measure, skin_w, lch, _curve, _soft, _wrap

FEAT = ['key', 'contrast', 'warm_b', 'warm_a', 'chroma', 'sky', 'person', 'tex', 'dark']
FW = np.array([1.0, 1.0, 1.0, 0.6, 0.8, 0.8, 0.8, 0.8, 0.5])          # 상황 특징별 중요도
MW = np.array([0.3, 0.3, 0.3, 0.3, 0.3, 1.0, 1.0, 1.0, 0.3])        # 상황 매칭 가중: 내용 특징(하늘·사람·질감)은 크게, 톤 특징(밝기·대비·색온도·채도·어두움)은 필터가 바꾸는 값이라 작게
SCALAR = ['p1', 'p5', 'p50', 'p95', 'p99', 'col_C50', 'col_C75', 'col_C90', 'vivid_C97']
SKIN = ['skin_L', 'skin_C', 'skin_h']


def skin2(L, C, h):
    """피부 후보(0~1), adapt.skin_w보다 좁다: 색상 38~84°·채도 8~34. 옷 색(살구·연어·붉은 계열 ~30°)이 피부로 잡혀 색상각이 밀리는 결함 방지."""
    return (np.clip((h - 36) / 6, 0, 1) * np.clip((86 - h) / 8, 0, 1) * np.clip((C - 8) / 4, 0, 1) * np.clip((36 - C) / 6, 0, 1)
            * np.clip((L - 22) / 6, 0, 1) * np.clip((90 - L) / 6, 0, 1)).astype(np.float32)


def tints2(lab, pm=None, n=60000, seed=0):
    """무채색 틴트(그림자·중간·밝은 곳) 측정. 하늘(밝고 푸른 저채도 영역)·피부는 제외: 레퍼런스의 청록은 하늘 색이지 사진 전체 색조가 아닌데, 그대로 옮기면 스튜디오 벽이 청록으로 물든다."""
    f = lab.reshape(-1, 3); w = None if pm is None else pm.reshape(-1)
    if len(f) > n:
        ix = np.random.default_rng(seed).choice(len(f), n, replace=False); f = f[ix]; w = None if w is None else w[ix]
    L, C, h = lch(f); sk = skin2(L, C, h)
    if w is not None: sk = sk * (w > .5)
    sky = (f[:, 2] < -3) & (L > 38)
    neu = (C < 10) & (sk < .5) & ~sky; out = {}
    for nm, lo, hi in (('sh', 0, 35), ('md', 35, 65), ('hi', 65, 101)):
        z = neu & (L >= lo) & (L < hi)
        out[f'tint_{nm}'] = [float(f[z, 1].mean()), float(f[z, 2].mean())] if z.sum() > 300 else None
    return out


DEF_TUNE = dict(c1=(-1.5, 3), c5=(-2, 5), c50=(-10, 10), c95=(-8, 6), c99=(-6, 4), slope=(0.55, 1.7), chroma=(0.6, 1.12), skinL=8, skinC=(0.85, 1.35))


def _curve2(ph, look, s, T):
    """adapt._curve와 같은 밝기 곡선, 단 이동 상한·기울기 한계를 T로 조절(육안 피드백: 색이 뜨거나 탁해지지 않게 검정 들림·채도 감소 억제)."""
    for _ in range(8):
        t1 = ph['p1'] + np.clip(look['p1'] - ph['p1'], *T['c1']) * s
        t5 = ph['p5'] + np.clip(look['p5'] - ph['p5'], *T['c5']) * s
        t50 = ph['p50'] + np.clip(look['p50'] - ph['p50'], *T['c50']) * s
        t95 = ph['p95'] + np.clip(look['p95'] - ph['p95'], *T['c95']) * s
        t99 = min(98.5, ph['p99'] + np.clip(look['p99'] - ph['p99'], *T['c99']) * s)
        xs = [0, ph['p1'], ph['p5'], ph['p50'], ph['p95'], ph['p99'], 100]; ys = [0, t1, t5, t50, t95, t99, 100]
        kx, ky = [xs[0]], [ys[0]]
        for x, y in zip(xs[1:], ys[1:]):
            if x > kx[-1] + 1.0 and y > ky[-1] + 0.5: kx.append(x); ky.append(y)
        if kx[-1] < 100: kx.append(100); ky.append(max(100, ky[-1] + .5))
        g = np.linspace(0, 100, 1001); lut = np.interp(g, kx, ky)
        k = np.exp(-0.5 * (np.arange(-40, 41) / 14.0) ** 2); k /= k.sum()
        lut = np.convolve(np.pad(lut, 40, mode='edge'), k, mode='valid')[:1001]; lut[0] = 0; lut = np.maximum.accumulate(lut)
        sl = np.diff(lut)[50:950] / (g[1] - g[0])
        if sl.max() <= T['slope'][1] and sl.min() >= T['slope'][0]: break
        s *= 0.8
    return g, lut


def skin_stats(lab, pm):
    """사람 마스크 안 피부 후보의 밝기·채도·색상 중앙값. 후보가 사람 면적 대비 너무 넓으면(옷일 가능성) 신뢰 낮춤."""
    L, C, h = lch(lab); sk = skin2(L, C, h) * (pm > .5)
    ok = sk > .5; n = int(ok.sum()); pa = max(int((pm > .5).sum()), 1)
    if n < 300: return None
    return dict(skin_L=float(np.median(L[ok])), skin_C=float(np.median(C[ok])), skin_h=float(np.median(h[ok])), skin_n=n, frac=n / pa)


def features(lab, pm=None, n=60000, seed=0):
    """사진 1장의 '상황' 특징 벡터. lab (H,W,3), pm 사람마스크(0~1)."""
    L2 = lab[..., 0]; gy, gx = np.gradient(L2); tex = float(np.hypot(gx, gy).mean())      # 질감(접사일수록 큼)
    f = lab.reshape(-1, 3)
    if len(f) > n: f = f[np.random.default_rng(seed).choice(len(f), n, replace=False)]
    L, C, h = lch(f); neu = C < 12
    wb = float(np.median(f[neu, 2])) if neu.sum() > 300 else float(np.median(f[:, 2]))
    wa = float(np.median(f[neu, 1])) if neu.sum() > 300 else float(np.median(f[:, 1]))
    p5, p50, p95 = np.percentile(L, [5, 50, 95])
    sky = float(((f[:, 2] < -5) & (L > 40) & (C > 8)).mean())
    person = 0.0 if pm is None else float((pm > .5).mean())
    return np.array([p50, p95 - p5, wb, wa, float(C.mean()), sky, person, tex, float((L < 15).mean())], np.float64)


def _kmeans(X, k, seed=0, iters=60):
    rng = np.random.default_rng(seed); c = [X[rng.integers(len(X))]]
    for _ in range(1, k):                                                 # k-means++ 초기화
        d = np.min([((X - ci) ** 2).sum(1) for ci in c], axis=0); c.append(X[rng.choice(len(X), p=d / d.sum())] if d.sum() > 0 else X[rng.integers(len(X))])
    c = np.array(c)
    for _ in range(iters):
        lab = np.argmin(((X[:, None] - c[None]) ** 2).sum(2), 1); nc = np.array([X[lab == i].mean(0) if (lab == i).any() else c[i] for i in range(k)])
        if np.allclose(nc, c): break
        c = nc
    return lab, c


def _merge_looks(ms):
    """여러 장의 측정을 중앙값으로 합쳐 한 묶음의 룩(look)으로. 사람이 없는 장은 피부값에서 제외."""
    look = {}
    for k in SCALAR:
        v = [m[k] for m in ms if m.get(k) is not None]
        if v: look[k] = float(np.median(v))
    sk = [m for m in ms if m.get('has_person') and m.get('skin_n', 0) > 300]
    look['skin_n'] = int(sum(m['skin_n'] for m in sk))
    for k in SKIN:
        v = [m[k] for m in sk if m.get(k) is not None]
        if v and len(sk) >= 1: look[k] = float(np.median(v))
    for nm in ('sh', 'md', 'hi'):
        v = [m[f'tint_{nm}'] for m in ms if m.get(f'tint_{nm}')]
        if v: look[f'tint_{nm}'] = [float(np.median([a[0] for a in v])), float(np.median([a[1] for a in v]))]
    return look


def build(link, k=None, seed=1):
    import fit4, refgate
    names, ms, fs = [], [], []
    for fp in sorted(glob.glob(fit4.REF + fit4.PREFIX[link] + '*')):
        im = fit4.fit.trim_border(Image.open(fp).convert('RGB')); im.thumbnail((320, 320), Image.LANCZOS)
        lab = rgb2lab(np.asarray(im, np.float32) / 255)
        if (lab[..., 0] > 96).mean() > .55 and np.hypot(lab[..., 1], lab[..., 2]).mean() < 3: continue   # 로고·흰 이미지 제외
        t = tempfile.mktemp(suffix='.jpg'); im.save(t); pm = refgate.person_mask(t, im.size); os.remove(t)
        pm = pm.astype(np.float32) if pm is not None else np.zeros(lab.shape[:2], np.float32)
        m = measure(lab, pm); m['has_person'] = bool((pm > .5).mean() > 0.01)
        m.update(tints2(lab, pm))
        for kk in SKIN + ['skin_n']: m.pop(kk, None)
        ss = skin_stats(lab, pm) if m['has_person'] else None
        if ss and ss['frac'] < 0.5: m.update({k: ss[k] for k in SKIN + ['skin_n']})
        else: m['has_person'] = False
        ms.append(m); fs.append(features(lab, pm)); names.append(os.path.basename(fp))
    F = np.array(fs); mu = F.mean(0); sd = F.std(0) + 1e-6; Z = (F - mu) / sd * FW
    k = k or max(2, min(4, len(F) // 6)); lab_, cen = _kmeans(Z, k, seed)
    Zm = (F - mu) / sd * MW
    clusters = []
    for i in range(k):
        idx = np.where(lab_ == i)[0]
        if len(idx) == 0: continue
        d_in = np.sqrt(((Z[idx] - cen[i]) ** 2).sum(1)); cm = Zm[idx].mean(0); d_m = np.sqrt(((Zm[idx] - cm) ** 2).sum(1))
        clusters.append(dict(centroid=cen[i].tolist(), centroid_m=cm.tolist(), spread_m=float(np.median(d_m) + 1e-3), n=int(len(idx)), spread=float(np.median(d_in) + 1e-3), members=[names[j] for j in idx], look=_merge_looks([ms[j] for j in idx]),
                             feat=dict(zip(FEAT, (F[idx].mean(0)).round(3).tolist()))))
    out = dict(link=link, feat_names=FEAT, weights=FW.tolist(), mu=mu.tolist(), sd=sd.tolist(), n_images=len(F), clusters=clusters, global_look=_merge_looks(ms),
               sigma=float(np.median([c['spread'] for c in clusters])), sigma_m=float(np.median([c['spread_m'] for c in clusters])), match_w=MW.tolist())
    json.dump(out, open(os.path.join(H, '..', 'filters', f'{link}.look2.json'), 'w'), ensure_ascii=False, indent=1)
    return out


def situate(f, look2):
    """사진 특징 f → (묶음 가중치, 신뢰도 0.25~1, 혼합 look). 어느 묶음과도 멀면(레퍼런스에 없는 상황) 신뢰도를 낮춘다."""
    z = (f - np.array(look2['mu'])) / np.array(look2['sd']) * np.array(look2['match_w'])
    d = np.array([np.sqrt(((z - np.array(c['centroid_m'])) ** 2).sum()) for c in look2['clusters']])
    sig = max(look2['sigma_m'], 0.3); w = np.exp(-0.5 * (d / (1.1 * sig)) ** 2); w = w / w.sum() if w.sum() > 1e-9 else np.ones(len(d)) / len(d)
    conf = float(np.clip(1.0 - 0.8 * max(0.0, d.min() / sig - 1.5) / 2.0, 0.5, 1.0))   # 가장 가까운 묶음이 평균 퍼짐의 1.5배 넘게 멀면 감소
    look = {}
    for k in SCALAR + SKIN:
        pairs = [(wi, c['look'][k]) for wi, c in zip(w, look2['clusters']) if c['look'].get(k) is not None]
        if pairs:
            ws = np.array([p[0] for p in pairs]); look[k] = float(np.dot(ws, [p[1] for p in pairs]) / ws.sum())
    look['skin_n'] = int(max(c['look'].get('skin_n', 0) for c in look2['clusters']))
    for nm in ('sh', 'md', 'hi'):
        pairs = [(wi, c['look'][f'tint_{nm}']) for wi, c in zip(w, look2['clusters']) if c['look'].get(f'tint_{nm}')]
        if pairs:
            ws = np.array([p[0] for p in pairs]); look[f'tint_{nm}'] = [float(np.dot(ws, [p[1][i] for p in pairs]) / ws.sum()) for i in (0, 1)]
    return w, conf, look, d


def apply(rgb, look2, strength=1.0, pmask=None, info=None, tune=None):
    """상황 판별 → 묶음 룩 혼합 → 부위별 이동. 틴트는 무채색에만, 색 있는 곳은 채도만(색상각 고정)."""
    T = dict(DEF_TUNE); T.update({k: (tuple(v) if isinstance(v, list) else v) for k, v in (tune or {}).items()})
    lab = rgb2lab(rgb).astype(np.float32); Hh, Ww = lab.shape[:2]
    pm = None if pmask is None else np.clip(pmask, 0, 1).astype(np.float32)
    f = features(lab, pm); w, conf, look, d = situate(f, look2)
    s = float(strength) * conf
    if info is not None: info.update(weights=[round(float(x), 2) for x in w], conf=round(conf, 2), dist=[round(float(x), 2) for x in d])
    has_person = pm is not None and float((pm > .5).mean()) > 0.004
    ph = measure(lab, pm)
    g, lut = _curve2(ph, look, s, T); lab[..., 0] = np.interp(lab[..., 0], g, lut).astype(np.float32)          # 1) 밝기 곡선
    L = lab[..., 0]; C = np.hypot(lab[..., 1], lab[..., 2]); h = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360
    skw = skin2(L, C, h) * (pm if has_person else 0)
    if has_person: skw = _soft(skw, max(2.0, Ww / 450))
    ph2 = tints2(lab, pm); d_t = {}                                                                         # 2) 무채색 틴트(그림자·중간·밝은 곳)
    for nm in ('sh', 'md', 'hi'):
        a, b = look.get(f'tint_{nm}'), ph2.get(f'tint_{nm}')
        d_t[nm] = (np.clip(np.array(a) - np.array(b), [-1.0, -1.0], [1.0, 2.5]) * s) if (a and b) else np.zeros(2)   # a(초록↔마젠타) ±1, b는 푸른 쪽 -1·따뜻한 쪽 +2.5까지: 독립 판정에서 차갑거나 초록·마젠타로 쏠린 칸이 가장 낮았음
    wsh = np.clip((48 - L) / 26, 0, 1); whi = np.clip((L - 52) / 24, 0, 1); wmd = np.clip(1 - wsh - whi, 0, 1)
    wt = np.clip((13 - C) / 7, 0, 1) * (1 - skw)                                                             # 무채색에만(색 있는 옷·소품은 틴트 0)
    for ch in (0, 1): lab[..., 1 + ch] += wt * (wsh * d_t['sh'][ch] + wmd * d_t['md'][ch] + whi * d_t['hi'][ch])
    ph3 = skin_stats(lab, pm) if has_person else None
    if ph3 and look.get('skin_n', 0) > 300 and 'skin_L' in look:                                             # 3) 피부(사람 영역만, 좁은 색상 창)
        sg_ = float(np.clip((0.45 - ph3['frac']) / 0.2, 0.2, 1.0))                                           # 후보가 사람 면적에 비해 넓으면(옷일 가능성) 약화
        if True:
            lab[..., 0] += skw * np.clip(look['skin_L'] - ph3['skin_L'], -T['skinL'], T['skinL']) * s * sg_
            rc = np.clip(look['skin_C'] / max(ph3['skin_C'], 1), *T['skinC']); dh = np.clip(_wrap(look['skin_h'] - ph3['skin_h']), -6, 6) * s * sg_
            C = np.hypot(lab[..., 1], lab[..., 2]); hh = np.degrees(np.arctan2(lab[..., 2], lab[..., 1]))
            C = C * (1 + (rc - 1) * s * sg_ * skw); hh = np.radians(hh + dh * skw); lab[..., 1] = C * np.cos(hh); lab[..., 2] = C * np.sin(hh)
    C = np.hypot(lab[..., 1], lab[..., 2]); ph4 = measure(lab, pm)                                           # 4) 채도(색상각 유지)·진한 색 한계
    if look.get('col_C75') and ph4.get('col_C75'):
        r = np.clip(look['col_C75'] / ph4['col_C75'], *T['chroma']); k = 1 + (r - 1) * s * (1 - skw) * np.clip((C - 6) / 6, 0, 1)
        lab[..., 1] *= k; lab[..., 2] *= k; C = C * k
    if look.get('vivid_C97') and ph4.get('vivid_C97') and ph4['vivid_C97'] > look['vivid_C97'] * 1.05:
        cap = look['vivid_C97'] * 1.05; over = np.clip(C - cap, 0, None); k = 1 - 0.5 * s * over / np.maximum(C, 1e-3)
        lab[..., 1] *= k; lab[..., 2] *= k
    return lab2rgb(lab)


if __name__ == '__main__':
    if sys.argv[1] == 'build':
        for l in (sys.argv[2:] or ['nancy', 'cottle', 'r19']):
            o = build(l); print(f"{l}: 사진 {o['n_images']}장 → 상황 묶음 {len(o['clusters'])}개, sigma {o['sigma']:.2f}")
            for i, c in enumerate(o['clusters']):
                print(f"  [{i}] {c['n']}장  " + ' '.join(f'{k}={v:.2f}' for k, v in c['feat'].items()) + f"  | 목표 p50 {c['look'].get('p50', 0):.0f} 채도75 {c['look'].get('col_C75', 0):.1f}  예: {', '.join(c['members'][:3])}")
