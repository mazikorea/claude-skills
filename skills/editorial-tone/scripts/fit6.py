"""film4 재적합 3단계(조명·분위기만 따라가기): 물건 색(색상대 hs·cb)은 거의 고정하고, 밝기곡선·전체채도·틴트만 맞춘다.
학습 풀 = 내 촬영 RAW 짝수 번째(×4) + FiveK 12장(피부 보호용). 시작점 = 항등. 사용: OUT=work7 python3 fit6.py <링크>"""
import sys, os, json, pickle, numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import fit4, film4
fit4.WT['band'] = 0.0                                   # 색상대(물건 색) 목표는 끄기
for i in range(6): film4.BOUNDS[f'hs{i}'] = (-3, 3); film4.BOUNDS[f'cb{i}'] = (0.9, 1.12)
l = sys.argv[1]; W = os.path.join(H, '..', os.environ.get('OUT', 'work7'))
D = pickle.load(open(fit4.CACHE + '/prep.pkl', 'rb')); U = pickle.load(open(W + '/user.pkl', 'rb')); Utr = [u for i, u in enumerate(U) if i % 2 == 0]
xs = [u[1] for u in Utr] * 4 + [d[1] for d in D[:12]]; ms = [u[2] for u in Utr] * 4 + [d[2] for d in D[:12]]
sp = fit4.pool_of(xs, ms); rf = fit4.features(fit4.pool_of(fit4.ref_images(l)))
loss, to_p, u0, out_feat, render, penal = fit4.make_loss(sp, rf, reg=0.25)
bv, bu = fit4.cmaes(loss, u0, sigma0=.2, iters=int(os.environ.get('ITERS', 90)), seed=int(os.environ.get('SEED', 0)), log=True)
p = to_p(bu); json.dump(dict(링크=l, 손실=float(bv), params={k: float(v) for k, v in p.items()}), open(f'{W}/{l}.json', 'w'), ensure_ascii=False, indent=1); print('완료', l, bv)
