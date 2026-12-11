"""film4 재적합 2단계: FiveK + 내 촬영 RAW(짝수 번째만 학습, 홀수는 시험용) 풀에서 기존 v2 파라미터를 시작점으로 미세 조정.
사용: python3 fit5.py <nancy|cottle|r19>  → work5/<링크>.json"""
import sys, os, json, pickle, numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import fit4, film4
l = sys.argv[1]; W5 = os.path.join(H, '..', os.environ.get('OUT','work5'))
D = pickle.load(open(fit4.CACHE + '/prep.pkl', 'rb')); U = pickle.load(open(W5 + '/user.pkl', 'rb'))
Utr = [u for i, u in enumerate(U) if i % 2 == 0]
xs = [d[1] for d in D] + [u[1] for u in Utr] * 3; ms = [d[2] for d in D] + [u[2] for u in Utr] * 3
sp = fit4.pool_of(xs, ms); rf = fit4.features(fit4.pool_of(fit4.ref_images(l)))
loss, to_p, u0, out_feat, render, penal = fit4.make_loss(sp, rf)
p0 = json.load(open(os.path.join(H, '..', 'work4', 'v2', l + '.json')))['params']
keys = film4.KEYS; lo = np.array([film4.BOUNDS.get(k, (0, 1))[0] for k in keys]); hi = np.array([film4.BOUNDS[k][1] for k in keys])
x0 = np.clip((np.array([p0.get(k, film4.IDENT[k]) for k in keys]) - lo) / (hi - lo), 0, 1)
bv, bu = fit4.cmaes(loss, x0, sigma0=float(os.environ.get('SIG', .10)), iters=int(os.environ.get('ITERS', 80)), seed=int(os.environ.get('SEED', 0)), log=True)
p = to_p(bu); json.dump(dict(링크=l, 손실=float(bv), params={k: float(v) for k, v in p.items()}), open(f'{W5}/{l}.json', 'w'), ensure_ascii=False, indent=1); print('완료', l, bv)
