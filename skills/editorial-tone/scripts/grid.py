"""한눈 비교 시트: 행=사진, 열=원본|필터들. 사용: grid.py <필터결과폴더> <RAW폴더> <출력.jpg> <필터,필터,..> [셀너비]"""
import sys, os, glob
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import film2, fit4
out_dir, raw_dir, dst, names = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4].split(','); W = int(sys.argv[5]) if len(sys.argv) > 5 else 520
bases = sorted({os.path.basename(f).rsplit('_', 1)[0] for f in glob.glob(out_dir + '/*_' + names[0] + '.jpg')})
try: font = ImageFont.truetype('/System/Library/Fonts/AppleSDGothicNeo.ttc', 22)
except Exception: font = None
if len(sys.argv) > 6: bases = [b for b in bases if any(k in b for k in sys.argv[6].split(','))]
rows = []
for b in bases:
    raw = [f for f in glob.glob(raw_dir + '/' + b + '.*')][0]
    x = film2.normalize(fit4.load_raw_small(raw, 1600)); cells = [Image.fromarray((x * 255 + .5).astype(np.uint8))]
    cells += [Image.open(f'{out_dir}/{b}_{n}.jpg').convert('RGB') for n in names]
    t = []
    for c in cells: c = c.copy(); c.thumbnail((W, int(W * 1.45))); t.append(c)
    rows.append(t)
cols = ['원본'] + names; RH = [max(c.height for c in r) + 34 for r in rows]
S = Image.new('RGB', (W * len(cols) + 6 * (len(cols) - 1), sum(RH)), 'white'); d = ImageDraw.Draw(S)
for i, r in enumerate(rows):
    for j, c in enumerate(r):
        x0 = j * (W + 6); y0 = sum(RH[:i])
        d.text((x0 + 6, y0 + 4), cols[j], fill='black', font=font); S.paste(c, (x0, y0 + 30))
S.save(dst, quality=92); print(dst, S.size)
