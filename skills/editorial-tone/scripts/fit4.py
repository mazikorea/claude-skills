"""사진 묶음(링크별 레퍼런스) → film4 필터 자동 적합 + 검수.
사용:
  python3 fit4.py prep                      학습용 RAW를 작게 현상·자동 맞춤해 캐시(prep.pkl)
  python3 fit4.py fit <링크> [half]         링크= nancy|cottle|r19. half=레퍼런스 절반만으로 적합(일반화 시험용)
  python3 fit4.py score <링크> <필터json>    묶음 특징 오차 보고
특징(장면에 덜 흔들리는 묶음 통계): 밝기 분위수, 채도 분위수, 밝기대별 무채색 틴트, 색상대별 채도·색상 중앙값."""
import sys, os, glob, json, pickle, numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
from PIL import Image
from tone import rgb2lab, lab2rgb
import film2, film4, fit

REF = os.path.expanduser('~/Downloads/레퍼런스_Neighbour_20261207/all/')
PREFIX = dict(nancy='our_', cottle='cottle_', r19='r19_')
TRAIN = os.path.expanduser('~/Downloads/fivek/train/')
CACHE = os.path.join(H, '..', 'work4'); os.makedirs(CACHE, exist_ok=True)
NPX = int(os.environ.get('NPX', 7000))
FL1 = float(os.environ.get('FL1', 8)); FL5 = float(os.environ.get('FL5', 15))
QL = [1, 5, 10, 25, 50, 75, 90, 95, 99]; QC = [25, 50, 75, 90, 97]; ZE = [0, 20, 40, 60, 80, 101]


def sample(lab, n=None, seed=1):
    n = n or NPX; f = lab.reshape(-1, 3)
    if len(f) > n: f = f[np.random.default_rng(seed).choice(len(f), n, replace=False)]
    return f.astype(np.float32)


def load_raw_small(p, size=220, full=False):
    import rawpy
    if p.lower().endswith('.cr2'):   # CR2는 렌즈 보정이 들어가는 film2 경로 사용
        im = Image.fromarray((film2.load_any(p)[0] * 255 + .5).astype(np.uint8)); im.thumbnail((size, size), Image.LANCZOS)
        return np.asarray(im, np.float32) / 255
    with rawpy.imread(p) as r:
        a = r.postprocess(use_camera_wb=True, no_auto_bright=True, output_bps=16, half_size=not full,
                          output_color=rawpy.ColorSpace.sRGB, gamma=(2.4, 12.92))
    im = Image.fromarray((a / 257).astype(np.uint8)); im.thumbnail((size, size), Image.LANCZOS)
    return np.asarray(im, np.float32) / 255


def prep():
    import tempfile, refgate
    out = []
    for p in sorted(glob.glob(TRAIN + '*.dng')):
        try:
            x = film2.normalize(load_raw_small(p))
            t = tempfile.mktemp(suffix='.jpg'); Image.fromarray((x * 255 + .5).astype(np.uint8)).save(t)
            pm = refgate.person_mask(t, (x.shape[1], x.shape[0])); os.remove(t)
            out.append((os.path.basename(p), x, pm if pm is not None else np.zeros(x.shape[:2], bool)))
        except Exception as e: print('실패', p, e)
    pickle.dump(out, open(CACHE + '/prep.pkl', 'wb')); print('prep', len(out))


def ref_images(link, part=None):
    fs = sorted(glob.glob(REF + PREFIX[link] + '*'))
    ims = []
    for i, f in enumerate(fs):
        if part is not None and i % 2 != part: continue
        im = fit.trim_border(Image.open(f).convert('RGB')); im.thumbnail((220, 220), Image.LANCZOS)
        x = np.asarray(im, np.float32) / 255; lab = rgb2lab(x)
        if (lab[..., 0] > 96).mean() > .55 and np.hypot(lab[..., 1], lab[..., 2]).mean() < 3: continue   # 로고·빈 흰 이미지 제외
        ims.append(x)
    return ims


def features(P):
    """P: (N,3) Lab. 반환: 이름→벡터(nan=근거 부족)."""
    L, a, b = P.T; C = np.hypot(a, b); h = np.degrees(np.arctan2(b, a)) % 360
    f = {'qL': np.percentile(L, QL), 'qC': np.percentile(C, QC)}
    t = []
    for lo, hi in zip(ZE[:-1], ZE[1:]):
        m = (L >= lo) & (L < hi) & (C < 10)
        t += [a[m].mean(), b[m].mean()] if m.sum() > 300 else [np.nan, np.nan]
    f['tint'] = np.array(t)
    d = (h[:, None] - film4.HC + 180) % 360 - 180; near = np.abs(d).argmin(1); dn = np.take_along_axis(d, near[:, None], 1)[:, 0]
    bd = []
    for k in range(6):
        m = (near == k) & (np.abs(dn) < 30) & (C > 8)
        bd += [np.median(C[m]), np.median(dn[m])] if m.mean() > .015 else [np.nan, np.nan]
    f['band'] = np.array(bd)
    return f


SC = dict(qL=np.array([6, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 2.5, 6.0]), qC=2.5, tint=1.0, band=np.array([3, 5] * 6))   # 양끝(1·99%)은 느슨하게: 극단 그림자까지 따라가 뭉개지는 것 방지; WT = dict(qL=1.0, qC=1.0, tint=1.5, band=0.7)


WT = dict(qL=1.0, qC=1.0, tint=1.5, band=0.7)


def dist(f, r, detail=False):
    tot, det = 0.0, {}
    for k in ('qL', 'qC', 'tint', 'band'):
        d = (f[k] - r[k]) / SC[k]; ok = ~np.isnan(d)
        v = float(np.mean(d[ok] ** 2)) if ok.any() else 0.0
        tot += WT[k] * v; det[k] = v
    return (tot, det) if detail else tot


def pool_of(xs, masks=None):
    """(N,3) Lab. masks를 주면 (N,4): 4열 = 인물 마스크 안 피부색 픽셀 여부."""
    out = []
    for i, x in enumerate(xs):
        lab = rgb2lab(x)
        if masks is not None:
            L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]; C = np.hypot(a, b); h = np.degrees(np.arctan2(b, a)) % 360
            sk = masks[i] & (C > 6) & (C < 50) & (h > 10) & (h < 85) & (L > 30) & (L < 88)
            lab = np.concatenate([lab, sk[..., None].astype(np.float32)], -1)
        f = lab.reshape(-1, lab.shape[-1]); n = NPX
        if len(f) > n: f = f[np.random.default_rng(i + 3).choice(len(f), n, replace=False)]
        out.append(f.astype(np.float32))
    return np.concatenate(out)


def make_loss(srcpool, rfeat, reg=0.6):
    keys = film4.KEYS; lo = np.array([film4.BOUNDS.get(k, (0, 1))[0] for k in keys]); hi = np.array([film4.BOUNDS[k][1] for k in keys])
    u0 = (np.array([film4.IDENT[k] for k in keys]) - lo) / (hi - lo)
    def to_p(u): return dict(zip(keys, lo + np.clip(u, 0, 1) * (hi - lo)))
    Ls = srcpool[:, 0]; Cs = np.hypot(srcpool[:, 1], srcpool[:, 2]); skin = srcpool[:, 3] > .5 if srcpool.shape[1] > 3 else np.zeros(len(srcpool), bool)
    hs_ = np.degrees(np.arctan2(srcpool[:, 2], srcpool[:, 1])) % 360; neu = (Cs < 8) & (Ls > 40) & (Ls < 90)
    def render(p):
        lab = film4.grade_lab(srcpool[:, None, :3], p)[:, 0, :]
        rt = rgb2lab(lab2rgb(lab[:, None, :]))[:, 0, :]
        return lab, rt
    def out_feat(p): return features(render(p)[1])
    def penal(lab, rt, p=None):
        """감도 보호: 검정 뭉개짐·하이라이트 날림·색 범위 초과·과보정(원본에서 너무 멀어짐)에 벌점."""
        crush = np.mean((Ls > 10) & (rt[:, 0] < 3)); clip = np.mean((rt[:, 0] > 97.5) & (Ls < 90))
        gam = np.mean(np.hypot(*(lab[:, 1:] - rt[:, 1:]).T) > 5)
        dl = np.mean(np.abs(rt[:, 0] - Ls) > 22)                        # 밝기가 22 넘게 바뀐 픽셀 비율
        shade = np.mean(rt[:, 0] < 2) - np.mean(Ls < 2)                  # 순검정 증가분
        pen = 300 * crush + 300 * clip + 120 * gam + 25 * dl + 200 * max(shade, 0)
        if skin.any():   # 피부: 색상 5° 이내, 채도 +20% 이내
            ho = np.degrees(np.arctan2(rt[skin, 2], rt[skin, 1])) % 360; dh = np.abs((ho - hs_[skin] + 180) % 360 - 180)
            cr = np.hypot(rt[skin, 1], rt[skin, 2]) / np.maximum(Cs[skin], 1)
            pen += 4 * np.mean(np.maximum(dh - 5, 0) ** 2) + 60 * np.mean(np.maximum(cr - 1.2, 0) ** 2)
        co = np.hypot(rt[neu, 1], rt[neu, 2]); pen += 1.5 * np.mean(np.maximum(co - 10, 0) ** 2)      # 중성 벽·옷에 색 물듦 제한
        pen += 3 * max(np.mean(np.hypot(*(rt[:, 1:] - srcpool[:, 1:3]).T)) - 7, 0) ** 2 + 2 * max(np.mean(np.abs(rt[:, 0] - Ls)) - 9, 0) ** 2   # 전체 변화량
        p1, p5 = np.percentile(rt[:, 0], [1, 5]); pen += 8 * max(FL1 - p1, 0) ** 2 + 5 * max(FL5 - p5, 0) ** 2   # 검정 바닥 유지
        hc = Cs > 20
        if hc.any(): pen += 80 * np.mean(np.maximum(np.hypot(rt[hc, 1], rt[hc, 2]) / Cs[hc] - 1.06, 0) ** 2)   # 진한 색 과포화 제한
        if p is not None: pen += 50 * max(0.7 - np.mean([p[f's{i}'] for i in range(2, 6)]), 0) ** 2 * 100        # 중간톤 대비 하한(밋밋함 방지)
        return pen
    def loss(u):
        p = to_p(u); lab, rt = render(p)
        return dist(features(rt), rfeat) + penal(lab, rt, p) + reg * float(np.mean((np.clip(u, 0, 1) - u0) ** 2 / 0.04))
    return loss, to_p, u0, out_feat, render, penal


def cmaes(f, x0, sigma0=.18, iters=140, lam=22, seed=0, log=None):
    rng = np.random.default_rng(seed); n = len(x0); mu = lam // 2
    w = np.log(mu + .5) - np.log(np.arange(1, mu + 1)); w /= w.sum(); me = 1 / (w ** 2).sum()
    cc = (4 + me / n) / (n + 4 + 2 * me / n); cs = (me + 2) / (n + me + 5); c1 = 2 / ((n + 1.3) ** 2 + me)
    cm = min(1 - c1, 2 * (me - 2 + 1 / me) / ((n + 2) ** 2 + me)); dm = 1 + 2 * max(0, np.sqrt((me - 1) / (n + 1)) - 1) + cs
    chi = np.sqrt(n) * (1 - 1 / (4 * n) + 1 / (21 * n * n)); m = x0.copy(); s = sigma0
    pc = np.zeros(n); ps = np.zeros(n); C = np.eye(n); B = np.eye(n); D = np.ones(n); best = (f(m), m.copy())
    for g in range(iters):
        z = rng.standard_normal((lam, n)); y = (B @ (D * z).T).T; x = np.clip(m + s * y, 0, 1); y = (x - m) / s
        fv = np.array([f(xi) for xi in x]); ix = np.argsort(fv)
        if fv[ix[0]] < best[0]: best = (fv[ix[0]], x[ix[0]].copy())
        yw = w @ y[ix[:mu]]; m = np.clip(m + s * yw, 0, 1)
        isq = B @ np.diag(1 / D) @ B.T; ps = (1 - cs) * ps + np.sqrt(cs * (2 - cs) * me) * isq @ yw
        hs = np.linalg.norm(ps) / np.sqrt(1 - (1 - cs) ** (2 * (g + 1))) / chi < 1.4 + 2 / (n + 1)
        pc = (1 - cc) * pc + hs * np.sqrt(cc * (2 - cc) * me) * yw
        Y = y[ix[:mu]]; C = (1 - c1 - cm) * C + c1 * (np.outer(pc, pc) + (1 - hs) * cc * (2 - cc) * C) + cm * (Y.T * w) @ Y
        s *= np.exp((cs / dm) * (np.linalg.norm(ps) / chi - 1)); s = min(s, .5)
        C = (C + C.T) / 2; D2, B = np.linalg.eigh(C); D = np.sqrt(np.maximum(D2, 1e-20))
        if log and g % 10 == 0: print(f'  세대 {g} 최고 {best[0]:.3f} σ={s:.3f}', flush=True)
    return best


def fit_link(link, half=False, seed=0, iters=140):
    D = pickle.load(open(CACHE + '/prep.pkl', 'rb')); sp = pool_of([d[1] for d in D], [d[2] for d in D])
    part = 0 if half else None
    rf = features(pool_of(ref_images(link, part)))
    loss, to_p, u0, out_feat, render, penal = make_loss(sp, rf)
    base = dist(features(sp[:, :3]), rf)
    bv, bu = cmaes(loss, u0, iters=iters, seed=seed, log=True)
    p = to_p(bu); lab_, rt_ = render(p); fo = features(rt_)
    res = dict(링크=link, 벌점=round(float(penal(lab_, rt_, p)), 2), 원본_오차=round(base, 2), 결과_오차=round(dist(fo, rf), 2), params={k: float(v) for k, v in p.items()})
    if half:   # 쓰지 않은 나머지 절반 레퍼런스에 대한 오차 = 일반화
        rb = features(pool_of(ref_images(link, 1)))
        res['시험절반_오차'] = round(dist(fo, rb), 2); res['절반끼리_바닥'] = round(dist(features(pool_of(ref_images(link, 0))), rb), 2)
        res['시험절반_원본오차'] = round(dist(features(sp[:, :3]), rb), 2)
    return res


if __name__ == '__main__':
    c = sys.argv[1]
    if c == 'prep': prep()
    elif c == 'fit':
        half = 'half' in sys.argv[3:]; r = fit_link(sys.argv[2], half=half, seed=int(os.environ.get('SEED', 0)), iters=int(os.environ.get('ITERS', 140)))
        o = f"{CACHE}/{sys.argv[2]}{'_half' if half else ''}.json"; json.dump(r, open(o, 'w'), ensure_ascii=False, indent=1)
        print({k: v for k, v in r.items() if k != 'params'})
