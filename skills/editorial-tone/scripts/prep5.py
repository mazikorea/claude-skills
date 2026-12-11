"""내 촬영 RAW(도메인 일치용) 작게 현상 + 사람 마스크 캐시: work5/user.pkl"""
import sys, os, glob, pickle, tempfile, numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
from PIL import Image
import film2, fit4, refgate
SRC = sys.argv[1]; out = []
for p in sorted(glob.glob(SRC + '/*')):
    if not p.lower().endswith(('.cr3', '.nef', '.dng', '.arw')): continue
    x = film2.normalize(fit4.load_raw_small(p)); t = tempfile.mktemp(suffix='.jpg')
    Image.fromarray((x * 255 + .5).astype(np.uint8)).save(t); pm = refgate.person_mask(t, (x.shape[1], x.shape[0])); os.remove(t)
    out.append((os.path.basename(p), x, pm if pm is not None else np.zeros(x.shape[:2], bool)))
pickle.dump(out, open(os.path.join(H, '..', 'work5', 'user.pkl'), 'wb')); print('user', len(out))
