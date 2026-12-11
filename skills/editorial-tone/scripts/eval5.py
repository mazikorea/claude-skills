import sys,pickle,json,numpy as np
sys.path.insert(0,'.')
import fit4,film4
from tone import rgb2lab
wd=sys.argv[1]; U=pickle.load(open('../work5/user.pkl','rb')); T=[u for i,u in enumerate(U) if i%2==1]
P={l:json.load(open(f'{wd}/{l}.json'))['params'] for l in ['nancy','cottle','r19']}
RF={l:fit4.features(fit4.pool_of(fit4.ref_images(l))) for l in P}
for l,p in P.items():
    outs=[film4.apply(u[1],p) for u in T]; fo=fit4.features(fit4.pool_of(outs)); fs=fit4.features(fit4.pool_of([u[1] for u in T]))
    d={k:round(fit4.dist(fo,RF[k]),1) for k in RF}
    crush=np.mean([ (rgb2lab(o)[...,0]<3).mean()-(rgb2lab(u[1])[...,0]<3).mean() for o,u in zip(outs,T)])
    print(l,'시험6장 오차(원본→결과)',round(fit4.dist(fs,RF[l]),1),'→',d[l],'| 다른 링크까지 거리',{k:v for k,v in d.items() if k!=l},'| 순검정 증가 %.2f%%'%(crush*100),'| qC중앙 ref/out',round(RF[l]['qC'][1]),round(fo['qC'][1]))
